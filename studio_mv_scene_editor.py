"""Opt-in project-scoped participant shot composer. Separate from timeline edits.
Uses the existing scene recipe renderer; optional depth runtime is loaded on export.
"""
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from studio_mv_sprite_atlas import atlas_frames
from studio_mv_sequence_assets import publish as publish_clip

LOCK = threading.RLock()
KEY = re.compile(r'[a-f0-9]{64}\.png')
DEFAULT = dict(asset='', start=0., frames=24, x=.4, y=.8, end_x=.45, end_y=.8, height=.35, anchor_x=.25, anchor_y=.75, light=.6, shadow=.25, camera=0, track_x=.1, track_y=.6, track_w=.6, track_h=.35, columns=1, rows=1, contact=0, exposure=0)
V30_FIELDS=set(DEFAULT)-{"exposure"}
V29_FIELDS=V30_FIELDS-{"contact"}
LEGACY_FIELDS=V29_FIELDS-{"camera","track_x","track_y","track_w","track_h","columns","rows"}


class Edit(BaseModel):
    revision: int = Field(ge=0, strict=True)
    op: str = Field(pattern=r'^(save|undo|redo)$')
    scene: dict | None = None


class Reference(BaseModel):
    start: float = Field(ge=0, allow_inf_nan=False)


class Render(BaseModel):
    revision: int = Field(ge=0, strict=True)
    quality: str = Field(pattern=r'^(preview|720p|1080p|native)$')


def validate(scene, folder, duration):
    if not isinstance(scene, dict) or set(scene) not in (LEGACY_FIELDS,V29_FIELDS,V30_FIELDS,set(DEFAULT)):
        raise ValueError('Invalid scene fields')
    scene={**DEFAULT,**scene}
    asset = scene['asset']
    if not isinstance(asset, str) or not KEY.fullmatch(asset):
        raise ValueError('Choose a local transparent PNG')
    p = folder / asset
    if not p.is_file() or p.is_symlink() or p.stat().st_size>8*1024*1024 or hashlib.sha256(p.read_bytes()).hexdigest() != asset[:-4]:
        raise ValueError('Scene asset missing or changed')
    limits = dict(start=(0, duration), frames=(6,288), x=(.01,.99), y=(.01,.99), end_x=(.01,.99), end_y=(.01,.99), height=(.05,.85), anchor_x=(0,1), anchor_y=(0,1), light=(0,1), shadow=(0,.6))
    for k,(lo,hi) in limits.items():
        v=scene[k]
        if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi or (k=='frames' and type(v) is not int):
            raise ValueError('Invalid '+k)
    if scene['start']+scene['frames']/24>duration+1e-6:raise ValueError('Shot extends beyond original footage')
    if type(scene['camera']) is not int or scene['camera'] not in (0,1,2):raise ValueError('Invalid camera option')
    region=[scene[k] for k in ('track_x','track_y','track_w','track_h')]
    if any(type(v) not in (float,int) or not math.isfinite(v) for v in region):raise ValueError('Invalid camera region')
    x,y,w,h=region
    if min(x,y)<0 or min(w,h)<.1 or x+w>1 or y+h>1:raise ValueError('Invalid camera region')
    if scene['camera']==2 and w*h>.55:raise ValueError('Stationary surface must cover at most 55% of the frame')
    if scene['camera'] and any(not (x<=scene[a]<=x+w and y<=scene[b]<=y+h) for a,b in (('x','y'),('end_x','end_y'),('anchor_x','anchor_y'))):raise ValueError('Start, end and depth anchor must be inside camera region')
    c,r=scene['columns'],scene['rows']
    if type(c) is not int or type(r) is not int or not (1<=c<=12 and 1<=r<=12):raise ValueError('Invalid atlas grid')
    if type(scene['exposure']) is not int or scene['exposure'] not in (0,1,2):raise ValueError('Invalid exposure matching option')
    if type(scene['contact']) is not int or scene['contact'] not in (0,1):raise ValueError('Invalid contact lock option')
    if c*r>1:atlas_frames(p,c,r,scene['frames'])
    elif scene['contact']:raise ValueError('Contact lock requires an animated atlas')
    return dict(scene)


def read_state(folder):
    p=folder/'state.json'
    if p.is_symlink():raise ValueError('Invalid scene state')
    if not p.exists():return dict(revision=0,scene=None,undo=[],redo=[])
    if p.stat().st_size>65536:raise ValueError('Invalid scene state size')
    state=json.loads(p.read_text(encoding='utf-8'))
    if not isinstance(state,dict) or type(state.get('revision')) is not int or not all(isinstance(state.get(k),list) and len(state[k])<=16 for k in ('undo','redo')):raise ValueError('Invalid scene history')
    return state


def save_state(folder,state):
    fd,name=tempfile.mkstemp(prefix='.scene-',dir=folder)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(state,f,allow_nan=False)
        os.replace(name,folder/'state.json')
    finally:Path(name).unlink(missing_ok=True)


def public(state,folder,duration):
    return dict(revision=state['revision'],scene={**DEFAULT,**state['scene']} if state['scene'] is not None else None,can_undo=bool(state['undo']),can_redo=bool(state['redo']),assets=sorted(p.name for p in folder.iterdir() if KEY.fullmatch(p.name) and p.is_file() and not p.is_symlink()),duration=duration,defaults=DEFAULT)


def build_router(*,project_dir,read_project,probe_media,register_job,executor,jobs,job_lock,fail_job,check_cancel,sanitize_settings,render_recipe=None):
    router=APIRouter(prefix='/api/projects/{pid}/scene-shot')
    def context(pid):
        data=read_project(pid);root=project_dir(pid).resolve()
        if data.get('kind')!='clip_source' or data.get('status')!='ready':raise HTTPException(409,'Finish recording analysis first')
        source=root/data['source_file']
        if source.is_symlink() or source.resolve().parent!=root or not source.is_file():raise ValueError('Invalid source')
        info=probe_media(source);duration=float(info['duration'])
        if not info.get('has_video') or not math.isfinite(duration) or duration<=0:raise ValueError('No readable source video')
        folder=root/'participant-shots';folder.mkdir(exist_ok=True)
        if folder.is_symlink() or folder.resolve().parent!=root:raise ValueError('Invalid scene directory')
        return data,source,folder,duration,info
    def respond(fn):
        try:return fn()
        except (ValueError,OSError,RuntimeError,KeyError,TypeError,IndexError) as e:raise HTTPException(422,str(e)[:300]) from e
    def snapshot(folder,revision):
        state=read_state(folder)
        if state['revision']!=revision:raise HTTPException(409,'Scene changed; reload before editing')
        return state
    @router.get('')
    def get(pid:str):
        def work():
            _,_,folder,duration,_=context(pid)
            with LOCK:return public(read_state(folder),folder,duration)
        return respond(work)
    @router.post('/asset')
    def upload(pid:str,file:UploadFile=File(...)):
        def work():
            import io
            from PIL import Image
            _,_,folder,_,_=context(pid)
            raw=file.file.read(8*1024*1024+1)
            if len(raw)>8*1024*1024:raise ValueError('Artwork exceeds 8 MiB')
            with Image.open(io.BytesIO(raw)) as image:
                if image.format!='PNG' or not 2<=min(image.size) or max(image.size)>2048 or getattr(image,'n_frames',1)!=1:raise ValueError('Choose a single PNG up to 2048 px')
                rgba=image.convert('RGBA');lo,hi=rgba.getchannel('A').getextrema()
                if lo==255 or hi==0:raise ValueError('Artwork needs visible pixels and transparency')
                out=io.BytesIO();rgba.save(out,format='PNG');clean=out.getvalue()
            if len(clean)>8*1024*1024:raise ValueError('Decoded artwork exceeds 8 MiB')
            name=hashlib.sha256(clean).hexdigest()+'.png';p=folder/name
            with LOCK:
                if p.is_symlink():raise ValueError('Invalid asset path')
                if p.exists() and (not p.is_file() or p.stat().st_size>8*1024*1024 or hashlib.sha256(p.read_bytes()).hexdigest()!=name[:-4]):raise ValueError('Stored artwork changed')
                if not p.exists():
                    if sum(bool(KEY.fullmatch(f.name)) for f in folder.iterdir())>=8:raise ValueError('At most eight scene assets per project')
                    fd,tmp=tempfile.mkstemp(prefix='.asset-',dir=folder)
                    try:
                        with os.fdopen(fd,'wb') as f:f.write(clean)
                        os.replace(tmp,p)
                    finally:Path(tmp).unlink(missing_ok=True)
            return {'asset':name}
        try:return respond(work)
        finally:file.file.close()
    @router.post('/edit')
    def edit(pid:str,body:Edit):
        def work():
            _,_,folder,duration,_=context(pid)
            with LOCK:
                s=snapshot(folder,body.revision)
                if body.op=='save':
                    new=validate(body.scene,folder,duration)
                    if s['scene'] is not None and new=={**DEFAULT,**s['scene']}:return public(s,folder,duration)
                    s['undo']=(s['undo']+[s['scene']])[-16:];s['scene']=new;s['redo']=[]
                else:
                    other='redo' if body.op=='undo' else 'undo'
                    if not s[body.op]:raise ValueError('No '+body.op+' available')
                    s[other]=(s[other]+[s['scene']])[-16:];s['scene']=s[body.op].pop()
                    if s['scene'] is not None:validate(s['scene'],folder,duration)
                s['revision']+=1;save_state(folder,s);return public(s,folder,duration)
        return respond(work)
    @router.post('/reference')
    def reference(pid:str,body:Reference):
        def work():
            _,source,_,duration,_=context(pid)
            if body.start>=duration:raise ValueError('Reference outside footage')
            cmd=['ffmpeg','-v','error','-nostdin','-ss',str(body.start),'-i',str(source),'-map','0:v:0','-vf','scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1','-frames:v','1','-threads','1','-f','image2pipe','-c:v','mjpeg','pipe:1']
            raw=subprocess.run(cmd,capture_output=True,timeout=30,check=True).stdout
            if not raw.startswith(b'\xff\xd8'):raise ValueError('No source frame at that time')
            return {'image':base64.b64encode(raw).decode('ascii'),'start':body.start}
        try:return respond(work)
        except (subprocess.TimeoutExpired,subprocess.CalledProcessError) as e:raise HTTPException(422,'Could not read reference frame') from e
    @router.post('/render')
    def render(pid:str,body:Render):
        def work():
            data,source,folder,duration,info=context(pid)
            with LOCK:scene=validate(snapshot(folder,body.revision)['scene'],folder,duration)
            if body.quality=='native':
                # Coordinates were selected in a 16:9 reference; preserve that exact canvas.
                w,h=info.get('width',0),info.get('height',0)
                if any(type(v) is not int or v%2 or not 32<=v<=1920 for v in (w,h)) or w*9!=h*16:raise ValueError('Native export requires even 16:9 source dimensions up to 1920 pixels')
            else:w,h={'preview':(640,360),'720p':(1280,720),'1080p':(1920,1080)}[body.quality]
            job=register_job(pid,'scene_shot',sanitize_settings(data.get('settings') or {}))
            if not re.fullmatch(r'[a-f0-9]{32}',job):raise ValueError('Invalid scene job ID')
            dest=folder/(job+'.mp4')
            def worker():
                started=time.monotonic()
                try:
                    check_cancel(job)
                    with job_lock:jobs[job].update(stage='mv_render',progress=10)
                    with tempfile.TemporaryDirectory(prefix='.shot-',dir=folder) as tmp:
                        normalized=Path(tmp)/'source.mp4';n=scene['frames'];seconds=n/24
                        cmd=['ffmpeg','-v','error','-nostdin','-y','-ss',str(scene['start']),'-i',str(source),'-map','0:v:0','-vf',f'fps=24,scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1','-frames:v',str(n),'-an','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(normalized)]
                        subprocess.run(cmd,capture_output=True,check=True,timeout=60);check_cancel(job)
                        cfg=dict(mode='participant',asset=str(folder/scene['asset']),motion=[[0,scene['x'],scene['y'],scene['height']],[n-1,scene['end_x'],scene['end_y'],scene['height']]],depth_anchor=[scene['anchor_x'],scene['anchor_y']],light=scene['light'],shadow=scene['shadow'],contact_lock=bool(scene['contact']),exposure_match=bool(scene['exposure']),ambient_relight=scene['exposure']==2)
                        if scene['camera']:
                            cfg['static_surface' if scene['camera']==2 else 'track_region']=[scene[k] for k in ('track_x','track_y','track_w','track_h')]
                        if scene['columns']*scene['rows']>1:
                            sprites,registration=atlas_frames(cfg.pop('asset'),scene['columns'],scene['rows'],n,folder=tmp,cancel=lambda:check_cancel(job));cfg.update(sprites=sprites,registration=registration)
                        recipe=dict(fps=24,frames=n,size=[w,h],sources={'original':str(normalized)},performance=[0,n,'original',0],layers={'original':cfg})
                        if info.get('has_audio'):
                            audio=Path(tmp)/'audio.m4a';subprocess.run(['ffmpeg','-v','error','-nostdin','-y','-ss',str(scene['start']),'-i',str(source),'-t',str(seconds+.05),'-map','0:a:0','-af',f'atrim=duration={seconds:.9f},apad','-c:a','aac','-b:a','192k',str(audio)],capture_output=True,check=True,timeout=60);recipe['audio']=str(audio)
                        run=render_recipe
                        if run is None:from studio_mv_scene_render import render_recipe as run
                        rendered=Path(tmp)/'rendered.mp4';report=run(recipe,rendered,cancel=lambda:check_cancel(job));check_cancel(job)
                        with LOCK:
                            snapshot(folder,body.revision)
                            clip=None
                            if body.quality=='preview':os.replace(rendered,dest)
                            else:
                                if report.get('frames')!=n:raise ValueError('Scene render frame count mismatch')
                                clip=publish_clip(folder.parent,job,rendered,frames=n,quality=body.quality,revision=body.revision,start=scene['start'],cancel=lambda:check_cancel(job))
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'video':f'/api/projects/{pid}/scene-shot/output/{job}.mp4','revision':body.revision,'quality':body.quality,'report':report,'sequence_clip':clip})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start scene render') from exc
            return {'job_id':job}
        return respond(work)
    @router.get('/output/{filename}')
    def output(pid:str,filename:str):
        if not re.fullmatch(r'[a-f0-9]{32}\.mp4',filename):raise HTTPException(404,'Unknown scene export')
        _,_,folder,_,_=context(pid);p=folder/filename
        if not p.is_file() or p.is_symlink():raise HTTPException(404,'Scene export is not ready')
        return FileResponse(p,media_type='video/mp4',filename='SkellyMotion-Scene.mp4',content_disposition_type='inline')
    return router
