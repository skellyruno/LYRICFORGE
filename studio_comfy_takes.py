"""Operator-installed ComfyUI API workflows, loopback only.
No arbitrary workflows, custom node installation or cloud APIs exposed to clients.
"""
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
import uuid
from urllib.parse import urlencode
from studio_comfy_preflight import inspect_graph
from studio_comfy_graph import validate_output_graph
from studio_comfy_delivery import run_conform, verify_clock, publish_new

MAX_JSON=2_000_000
MAX_VIDEO=200*1024*1024
NAME=re.compile(r'[a-z0-9][a-z0-9_-]{0,39}')
FILE=re.compile(r'[A-Za-z0-9_.-]{1,180}')
TOKEN=re.compile(r'\$SKELL_[A-Z0-9_]+')


def installed():
    folder=os.environ.get('SKELL_COMFY_WORKFLOWS','');port=os.environ.get('SKELL_COMFY_PORT','')
    if not folder or not port.isdigit() or not 1<=int(port)<=65535:return None,{}
    p=Path(folder)
    if not p.is_absolute() or not p.is_dir() or p.is_symlink():return None,{}
    return int(port),{f.stem:f for f in sorted(p.glob('*.json'))[:64] if NAME.fullmatch(f.stem) and f.is_file() and not f.is_symlink() and f.stat().st_size<=MAX_JSON}


def native_frames(template, frames):
    """Smallest supported native frame count covering the 30fps edit clock."""
    if type(frames) is not int or not 24<=frames<=180:
        raise ValueError('Invalid shot clock')
    fps=template['fps'];needed=(frames*fps+29)//30
    grid=template.get('frame_grid')
    if grid is None:return needed
    first,step,last=(grid[k] for k in ('first','step','last'))
    count=first+max(0,(needed-first+step-1)//step)*step
    if count>last or count*30>frames*fps+60*fps:
        raise ValueError('Shot outside native model frame grid')
    return count


def read_template(path):
    raw=Path(path).read_bytes()
    if len(raw)>MAX_JSON:raise ValueError('Workflow exceeds template budget')
    t=json.loads(raw)
    if not isinstance(t,dict) or set(t) not in ({'graph','output_node','fps','width','height','references'},{'graph','output_node','fps','width','height','references','frame_grid'}):raise ValueError('Invalid ComfyUI workflow descriptor')
    g=t['graph'];refs=t['references'];fps=t['fps'];w=t['width'];h=t['height']
    if type(refs) is not int or not 0<=refs<=4 or type(fps) is not int or not 12<=fps<=60 or (w,h) not in ((640,360),(1280,720),(360,640),(720,1280),(512,512)):raise ValueError('Invalid workflow reference count or clock')
    if 'frame_grid' in t:
        grid=t['frame_grid']
        if (not isinstance(grid,dict) or set(grid)!={'first','step','last'}
                or any(type(v) is not int for v in grid.values())):
            raise ValueError('Invalid native frame grid')
        first,step,last=(grid[k] for k in ('first','step','last'))
        if not 1<=first<=last<=480 or not 1<=step<=64 or (last-first)%step:
            raise ValueError('Invalid native frame grid')
    if not isinstance(g,dict) or not 1<=len(g)<=256 or not isinstance(t['output_node'],str) or t['output_node'] not in g:raise ValueError('Invalid API graph/output node')
    tokens=set()
    def collect(x,depth=0):
        if depth>20:raise ValueError('Workflow nesting exceeds budget')
        if isinstance(x,str):
            if '$SKELL_' in x:
                if not TOKEN.fullmatch(x):raise ValueError('Workflow placeholders must occupy a complete input value')
                tokens.add(x)
        elif isinstance(x,list):
            for v in x:collect(v,depth+1)
        elif isinstance(x,dict):
            for v in x.values():collect(v,depth+1)
    for key,node in g.items():
        if not isinstance(node,dict) or not isinstance(node.get('class_type'),str) or not isinstance(node.get('inputs'),dict) or not key.isdigit():raise ValueError('Invalid ComfyUI API node')
        collect(node['inputs'])
    required={'$SKELL_TEXT','$SKELL_SEED','$SKELL_FRAMES'}|{f'$SKELL_REFERENCE_{i}' for i in range(1,refs+1)}
    if tokens!=required:raise ValueError('Workflow must bind text, seed, frames and every declared reference')
    validate_output_graph(g,t['output_node'],required)
    return t,hashlib.sha256(raw).hexdigest()


def catalog(*, versions=False):
    _,paths=installed();out=[]
    for k,p in paths.items():
        try:t,version=read_template(p)
        except (OSError,ValueError,TypeError,RecursionError):continue
        out.append({'id':k,'references':t['references'],'fps':t['fps'],'width':t['width'],'height':t['height'],**({'sha256':version} if versions else {}),**({'frame_grid':t['frame_grid']} if 'frame_grid' in t else {})})
    return out


class Client:
    def __init__(self,port):
        if type(port) is not int or not 1<=port<=65535:raise ValueError('Invalid local ComfyUI port')
        self.port=port
    def request(self,method,path,body=None,content_type='application/json',*,limit=MAX_JSON,target=None,cancel=lambda:None,timeout=20):
        # http.client neither follows redirects nor honors HTTP proxy environment variables.
        c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=timeout)
        try:
            c.request(method,path,body=body,headers={'Content-Type':content_type});r=c.getresponse()
            if r.status!=200:raise ValueError(f'Local ComfyUI rejected request ({r.status})')
            if target is None:
                raw=r.read(limit+1)
                if len(raw)>limit:raise ValueError('ComfyUI response exceeds budget')
                return json.loads(raw)
            with Path(target).open('xb') as f:
                total=0
                while True:
                    cancel();part=r.read(1024*1024)
                    if not part:break
                    total+=len(part)
                    if total>limit:raise ValueError('ComfyUI video exceeds budget')
                    f.write(part)
            if not total:raise ValueError('Empty ComfyUI video')
        finally:c.close()
    def post(self,path,payload):return self.request('POST',path,json.dumps(payload,allow_nan=False).encode())
    def upload(self,png):
        if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)>1_000_000:raise ValueError('Invalid reference frame')
        boundary='skell'+uuid.uuid4().hex;name=boundary+'.png';b=boundary.encode()
        body=b'--'+b+b'\r\nContent-Disposition: form-data; name="image"; filename="'+name.encode()+b'"\r\nContent-Type: image/png\r\n\r\n'+png+b'\r\n--'+b+b'\r\nContent-Disposition: form-data; name="type"\r\n\r\ninput\r\n--'+b+b'--\r\n'
        result=self.request('POST','/upload/image',body,'multipart/form-data; boundary='+boundary)
        if result.get('name')!=name or result.get('subfolder','')!='' or result.get('type','input')!='input':raise ValueError('Unexpected ComfyUI reference upload location')
        return name


def check_runtime(template):
    port,paths=installed()
    if template not in paths:raise ValueError('Choose an operator-installed ComfyUI workflow')
    t,version=read_template(paths[template]);client=Client(port)
    result=inspect_graph(t['graph'],lambda path,timeout:client.request('GET',path,timeout=timeout))
    return {**result,'template':template,'template_sha256':version,'notice':'Node metadata only; model loading, VRAM and inference are not verified.'}


def bind(t,text,seed,frames,refs):
    if not isinstance(text,str) or not 1<=len(text.strip())<=1800 or type(seed) is not int or not 0<=seed<=999999999 or type(frames) is not int or not 24<=frames<=180 or len(refs)!=t['references']:raise ValueError('Invalid shot prompt or reference count')
    # The template owns model-specific frame rounding; trim the returned footage, never loop it.
    values={'$SKELL_TEXT':text.strip(),'$SKELL_SEED':seed,'$SKELL_FRAMES':native_frames(t,frames)}
    values.update({f'$SKELL_REFERENCE_{i}':r for i,r in enumerate(refs,1)})
    def replace(x):
        if isinstance(x,str):return values.get(x,x)
        if isinstance(x,list):return [replace(v) for v in x]
        if isinstance(x,dict):return {k:replace(v) for k,v in x.items()}
        return x
    return {k:{**node,'inputs':replace(node['inputs'])} for k,node in t['graph'].items()}


def output_file(history,node):
    outputs=history.get('outputs',{}).get(node,{})
    files=[]
    for key in ('videos','gifs','images'):
        for item in outputs.get(key,[]):
            if not isinstance(item,dict):raise ValueError('Malformed ComfyUI output')
            if str(item.get('filename','')).lower().endswith('.mp4'):files.append(item)
    if len(files)!=1:raise ValueError('Workflow must return exactly one MP4 on its declared output node')
    f=files[0];name=f.get('filename','');sub=f.get('subfolder','')
    if not isinstance(name,str) or not FILE.fullmatch(name) or not isinstance(sub,str) or len(sub)>180 or (sub and any(not FILE.fullmatch(p) or p in ('.','..') for p in sub.split('/'))) or f.get('type')!='output':raise ValueError('Unsafe ComfyUI output location')
    return '/view?'+urlencode({'filename':name,'subfolder':sub,'type':'output'})


def normalize(src,dst,n,w,h,cancel):
    # Bound actual duration, dimensions and decoding cost before conforming.
    meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(src)],timeout=20))
    video=[s for s in meta['streams'] if s.get('codec_type')=='video']
    if len(video)!=1:raise ValueError('Expected one generated video stream')
    s=video[0];duration=float(s.get('duration',0));start=float(s.get('start_time',0))
    if (s.get('width'),s.get('height'))!=(w,h) or not math.isfinite(duration) or not n/30-.02<=duration<=n/30+2 or not math.isfinite(start) or abs(start)>.034:raise ValueError('Generated footage does not cover the requested clock/dimensions')
    cancel()
    run_conform(['ffmpeg','-v','error','-nostdin','-threads','2','-i',str(src),'-an','-vf','fps=30','-frames:v',str(n),'-c:v','libx264','-threads','2','-crf','18','-pix_fmt','yuv420p','-video_track_timescale','30000','-movflags','+faststart',str(dst)],cancel)
    rows=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(dst)],timeout=20))['streams']
    if len(rows)!=1 or rows[0].get('avg_frame_rate')!='30/1' or int(rows[0].get('nb_frames',0))!=n:raise ValueError('Generated take failed exact frame-count check')
    verify_clock(dst,n)
    cancel()


_RENDER_LOCK=threading.Lock()


def render(template,text,seed,n,refs,target,*,cancel=lambda:None,progress=lambda n:None,expected_version=None):
    # Serialize submissions from all Skell Motion projects in this process.
    # Do not hold the lock while waiting for a busy GPU; the caller may resume.
    cancel()
    if not _RENDER_LOCK.acquire(blocking=False):
        raise ValueError('Local generation is busy; resume when the active render finishes')
    try:
        return _render(template,text,seed,n,refs,target,cancel=cancel,progress=progress,expected_version=expected_version)
    finally:
        _RENDER_LOCK.release()


def _render(template,text,seed,n,refs,target,*,cancel,progress,expected_version):
    port,paths=installed()
    if template not in paths:raise ValueError('Choose an operator-installed ComfyUI workflow')
    path=paths[template];t,version=read_template(path)
    if expected_version is not None and version!=expected_version:raise ValueError('Workflow changed since campaign review')
    bind(t,text,seed,n,refs) # validate before uploads
    # Strict admission is opt-in for existing custom/local providers.
    if os.environ.get('SKELL_COMFY_PREFLIGHT')=='1':
        check=check_runtime(template)
        if check['template_sha256']!=version:raise ValueError('Workflow changed during runtime inspection')
        if check['status']!='compatible':raise ValueError('ComfyUI preflight: '+'; '.join(check['issues'])[:240])
    c=Client(port);prompt_id=None;target=Path(target).absolute()
    if target.exists() or target.is_symlink():raise ValueError('Refusing to overwrite generated take')
    try:
        cancel();names=[]
        for png in refs:cancel();names.append(c.upload(png))
        graph=bind(t,text,seed,n,names);cancel();queued=c.post('/prompt',{'prompt':graph,'client_id':uuid.uuid4().hex})
        prompt_id=str(queued.get('prompt_id',''))
        if not re.fullmatch(r'[a-fA-F0-9-]{36}',prompt_id):raise ValueError('Invalid ComfyUI prompt identifier')
        progress(15);deadline=time.monotonic()+1800
        while True:
            cancel();history=c.request('GET','/history/'+prompt_id).get(prompt_id)
            if history:
                status=history.get('status',{})
                if status.get('status_str')!='success' or not status.get('completed'):raise ValueError('ComfyUI workflow did not complete successfully')
                break
            if time.monotonic()>deadline:raise TimeoutError('ComfyUI take timed out')
            time.sleep(.5)
        progress(75);cancel()
        with tempfile.TemporaryDirectory(prefix='comfy-take-',dir=target.parent) as folder:
            src=Path(folder)/'generated.mp4';dst=Path(folder)/'conformed.mp4'
            c.request('GET',output_file(history,t['output_node']),target=src,limit=MAX_VIDEO,cancel=cancel)
            normalize(src,dst,n,t['width'],t['height'],cancel)
            if read_template(path)[1]!=version:raise ValueError('Workflow changed during generation')
            cancel();publish_new(dst,target)
        progress(100)
        return {'template':template,'template_sha256':version,'frames':n,'width':t['width'],'height':t['height'],'seed':seed,'engine':'comfyui-local','native_frames':native_frames(t,n),'prompt_id':prompt_id,'reference_sha256':[hashlib.sha256(p).hexdigest() for p in refs],'prompt_sha256':hashlib.sha256(text.strip().encode()).hexdigest()}
    except BaseException:
        # Delete only this queued prompt. Do not globally interrupt other users' jobs.
        # Running work may finish in ComfyUI; no result is published by Skell Motion.
        if prompt_id and re.fullmatch(r'[a-fA-F0-9-]{36}',prompt_id):
            try:c.post('/queue',{'delete':[prompt_id]})
            except Exception:pass
        raise
