"""Bounded opt-in cinematic scenes; only trusted built-in shaders execute.
Independent camera, mechanical phase and light keyframes. Optional local EGL backend.
"""
from pathlib import Path
import studio_cinematic_tracks as tracks
import studio_stage_scene as stage
import studio_sentinel as sentinel
from studio_atomic_publish import publish_staged
import json, math, os, struct, subprocess, tempfile, hashlib, time, re
TEMPLATES={'chamber','lock','seal'}
FIELDS={'camera':(0.,2.),'angle':(0.,1.),'motion':(0.,2.),'exposure':(.25,2.),'light':(.1,2.),'atmosphere':(0.,2.)}
FORMATS={(640,360),(960,540),(1280,720),(1920,1080),(3840,2160)}
QUALITIES={"preview":(640,360),"720p":(1280,720),"1080p":(1920,1080),"2160p":(3840,2160)}
MAX_PIXELS=3840*2160*180

def configured_backend():
    # Operator configuration only. Never accept an executable from a project request.
    value=os.environ.get("SKELL_SCENE_RENDERER", "")
    if not value:return None
    try:
        path=Path(value).resolve(strict=True)
        return path if path.is_file() and os.access(path,os.X_OK) else None
    except (OSError,ValueError):return None

def render_size(scene,quality):
    validate(scene)
    if quality not in QUALITIES:raise ValueError("Unsupported scene quality")
    w,h=QUALITIES[quality]
    if w*h*scene["frames"]>MAX_PIXELS:raise ValueError("Scene exceeds render budget")
    return w,h
ROOT=Path(__file__).resolve().parent/'cinematic_scenes'
def validate(scene):
    if isinstance(scene,dict) and scene.get("schema")==4:return sentinel.validate(scene)
    if isinstance(scene,dict) and scene.get("schema")==3:return stage.validate(scene)
    if isinstance(scene,dict) and scene.get("schema")==2:return tracks.validate(scene)
    if not isinstance(scene,dict) or set(scene)!={'schema','template','frames','fps','keys'} or type(scene['schema']) is not int or scene['schema']!=1 or not isinstance(scene['template'],str) or scene['template'] not in TEMPLATES:raise ValueError('Invalid scene template')
    n=scene['frames'];fps=scene['fps'];keys=scene['keys']
    if type(n) is not int or not 2<=n<=1800 or type(fps) is not int or fps not in (24,30) or not isinstance(keys,list) or not 2<=len(keys)<=32:raise ValueError('Invalid scene clock or keys')
    last=-1
    for k in keys:
        if not isinstance(k,dict) or set(k)!={'frame','ease',*FIELDS} or type(k['frame']) is not int or not last<k['frame']<n or k['ease'] not in ('linear','smooth','hold'):raise ValueError('Invalid scene key')
        for f,(lo,hi) in FIELDS.items():
            v=k[f]
            if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('Scene key outside bounds: '+f)
        last=k['frame']
    if keys[0]['frame']!=0 or last!=n-1:raise ValueError('Scene keys must cover entire clip')
    return scene

def sample(scene,frame):
    validate(scene)
    if scene["schema"] in (3,4):raise ValueError("Use native stage/character rendering for this scene")
    if scene["schema"]==2:return tracks.sample(scene,frame)
    if type(frame) is not int or not 0<=frame<scene['frames']:raise ValueError('Frame outside scene')
    for a,b in zip(scene['keys'],scene['keys'][1:]):
        if frame<b['frame']:
            p=(frame-a['frame'])/(b['frame']-a['frame']);p=0 if a['ease']=='hold' else p*p*(3-2*p) if a['ease']=='smooth' else p
            return tuple(a[f]+(b[f]-a[f])*p for f in FIELDS)
    return tuple(scene['keys'][-1][f] for f in FIELDS)

def scene_id(scene,width,height):
    validate(scene)
    if (width,height) not in FORMATS:raise ValueError('Unsupported scene format')
    source=(ROOT/(scene['template']+'.frag')).read_bytes()+(ROOT/'renderer.c').read_bytes()
    # Keep take identity tied to the bundled Windows implementation as well.
    if (ROOT/'renderer-wgl.h').is_file():source+=(ROOT/'renderer-wgl.h').read_bytes()
    if scene['schema'] in (3,4):source+=Path(stage.__file__).read_bytes()
    if scene['schema']==4:source+=Path(sentinel.__file__).read_bytes()
    return 'scene-'+hashlib.sha256(json.dumps([scene,width,height],sort_keys=True,separators=(',',':')).encode()+source).hexdigest()[:16]

def render(scene,out,*,backend,width=1280,height=720,timeout=600,cancel=None,progress=None,stage_payload=None):
    validate(scene)
    if (width,height) not in FORMATS or width*height*scene['frames']>MAX_PIXELS:raise ValueError('Scene exceeds render budget')
    backend=Path(backend).resolve(strict=True);out=Path(out);out.parent.mkdir(parents=True,exist_ok=True)
    if out.exists() or out.is_symlink():raise FileExistsError('Refusing to overwrite existing scene media')
    is_stage=scene['schema'] in (3,4)
    if is_stage and not stage.supported(backend):raise ValueError('Install a stage-capable native renderer (R18 or newer)')
    payload=sentinel.payload(scene) if scene['schema']==4 else stage.payload(scene) if is_stage else tracks.renderer_payload(scene) if scene['schema']==2 else b''.join(struct.pack('=6f',*sample(scene,i)) for i in range(scene['frames']))
    if stage_payload is not None:
        if scene['schema']!=3 or type(stage_payload) is not bytes or len(stage_payload)!=scene['frames']*109*4:
            raise ValueError('Invalid internal directed stage payload')
        payload=stage_payload
    child_options={'creationflags':getattr(subprocess,'CREATE_NO_WINDOW',0)} if os.name=='nt' else {}
    last_frame=0
    def report(log):
        nonlocal last_frame
        if progress is None:return
        marks=re.findall(r'^SKELL_FRAME (\d+)/(\d+)$',log.read_text(errors='replace'),re.M)
        if marks:
            n,total=map(int,marks[-1])
            if total==scene['frames'] and last_frame<n<=total:
                last_frame=n;progress(n)
    with tempfile.TemporaryDirectory(prefix='.scene-',dir=out.parent) as tmp:
        p=Path(tmp);keys=p/'keys.bin';keys.write_bytes(payload);video=p/'scene.mp4';log=p/'renderer.log'
        with keys.open('rb') as src,log.open('wb') as err:
            r=subprocess.Popen([str(backend),str(ROOT/(scene['template']+'.frag')),str(width),str(height),str(scene['frames']),'stage-v1' if is_stage else '0'],stdin=src,stdout=subprocess.PIPE,stderr=err,**child_options);f=None
            try:
                f=subprocess.Popen(['ffmpeg','-v','error','-nostdin','-f','rawvideo','-pixel_format','rgb24','-video_size',f'{width}x{height}','-framerate',str(scene['fps']),'-i','-','-an','-c:v','libx264','-threads','1','-preset','fast','-crf','17','-pix_fmt','yuv420p','-movflags','+faststart',str(video)],stdin=r.stdout,stdout=subprocess.DEVNULL,stderr=err,**child_options)
                r.stdout.close();deadline=time.monotonic()+timeout
                while True:
                    if cancel:cancel()
                    report(log)
                    if time.monotonic()>deadline:raise TimeoutError('Scene render exceeded time budget')
                    try:rc=f.wait(timeout=.25);break
                    except subprocess.TimeoutExpired:continue
                rr=r.wait(timeout=10)
                if cancel:cancel()
                if rc or rr:raise RuntimeError('Scene render failed: '+log.read_text(errors='replace')[-1200:])
                report(log)
            finally:
                for proc in (f,r):
                    if proc is not None and proc.poll() is None:proc.kill();proc.wait()
        j=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=nb_read_frames,width,height,r_frame_rate,avg_frame_rate,duration','-of','json',str(video)],timeout=60,**child_options))['streams'][0]
        if (int(j['nb_read_frames']),j['width'],j['height'],j['r_frame_rate'])!=(scene['frames'],width,height,f"{scene['fps']}/1"):raise RuntimeError('Scene frame clock mismatch')
        if j["avg_frame_rate"]!=f"{scene['fps']}/1" or abs(float(j["duration"])-scene["frames"]/scene["fps"])>.001:raise RuntimeError("Scene duration mismatch")
        if cancel:cancel()
        publish_staged(video,out)
    return {'id':scene_id(scene,width,height),'frames':scene['frames'],'width':width,'height':height,'fps':scene['fps']}
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('scene',type=Path);p.add_argument('output',type=Path);p.add_argument('--backend',type=Path,required=True);p.add_argument('--size',default='1280x720');a=p.parse_args();w,h=map(int,a.size.split('x'));print(json.dumps(render(json.loads(a.scene.read_text()),a.output,backend=a.backend,width=w,height=h)))
