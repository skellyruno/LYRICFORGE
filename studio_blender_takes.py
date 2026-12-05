"""Operator-configured Blender scene takes. No arbitrary paths/scripts from clients.
Templates must be trusted, self-contained .blend files installed by the operator.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from functools import lru_cache
from studio_media_probe import canonical_pts, stamp
from studio_registered_media import read_take, find_take
from studio_cycles_device import device_policy, DEVICE_SCRIPT
from studio_atomic_publish import publish_staged

ID=re.compile(r'blender-[a-f0-9]{16}')
TEMPLATE=re.compile(r'[a-z0-9][a-z0-9_-]{0,39}')
FORMATS={'preview':(640,360),'720p':(1280,720),'1080p':(1920,1080)}
MAX_BYTES=200*1024*1024
MAX_TAKES=24
LOCK=threading.RLock()
# Only fixed script and trusted template enter Blender. No client Python or drivers.
SCRIPT='''import bpy,sys
from pathlib import Path
'''+DEVICE_SCRIPT+'''
args=sys.argv[sys.argv.index('--')+1:]
folder,framing,n,w,h,seed,variant,device=args
scene=bpy.context.scene
camera_name='SKELL_'+framing.upper()+('' if int(variant)==1 else '_'+variant)
camera=bpy.data.objects.get(camera_name)
if camera is None or camera.type!='CAMERA':
    raise RuntimeError('Template needs camera '+camera_name)
scene.camera=camera
if int(w)<=640:
    scene.render.engine='BLENDER_WORKBENCH'
    scene.display.shading.light='STUDIO'
    scene.display.shading.color_type='MATERIAL'
    scene.display.shading.show_shadows=True
    scene.display.render_aa='5'
else:
    scene.render.engine='CYCLES'
    scene.cycles.device='CPU'
    if device!='CPU':
        prefs=bpy.context.preferences.addons['cycles'].preferences
        names=configure_gpu(prefs,device)
        scene.cycles.device='GPU'
        (Path(folder).parent/'cycles-device.txt').write_text(device+'\\n'+'\\n'.join(names),encoding='utf-8')
    # Preview remains Workbench. Production renders use bounded authored
    # quality, adaptive sampling and explicit CPU denoising.
    scene.cycles.samples=min(96,max(16,scene.cycles.samples))
    scene.cycles.use_adaptive_sampling=True
    scene.cycles.adaptive_threshold=.035
    scene.cycles.adaptive_min_samples=8
    scene.cycles.use_denoising=True
    if hasattr(scene.cycles,'denoiser'):scene.cycles.denoiser='OPENIMAGEDENOISE'
    if hasattr(scene.cycles,'denoising_use_gpu'):scene.cycles.denoising_use_gpu=False
    if hasattr(scene.cycles,'denoising_input_passes'):scene.cycles.denoising_input_passes='RGB_ALBEDO_NORMAL'
    for layer in scene.view_layers:
        if hasattr(layer,'cycles') and hasattr(layer.cycles,'use_denoising'):layer.cycles.use_denoising=True
    # Reuse static acceleration structures across authored animation frames.
    scene.render.use_persistent_data=True
    scene.cycles.seed=int(seed)
scene.render.fps=30
scene.render.fps_base=1
scene.render.resolution_x=int(w)
scene.render.resolution_y=int(h)
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG'
scene.render.image_settings.color_mode='RGB'
scene.render.filepath=str(Path(folder)/'frame-')
if not 0<=scene.frame_start<=9000 or scene.frame_start+int(n)>9999:
    raise RuntimeError('Template start frame outside supported range')
scene.frame_end=scene.frame_start+int(n)-1
scene.render.use_file_extension=True
scene.render.use_sequencer=False
scene.render.use_compositing=False
scene.render.use_border=False
bpy.ops.render.render(animation=True)
'''


@lru_cache(maxsize=64)
def _digest(path,size,mtime,ctime,inode):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
    return h.hexdigest()


def digest(p):
    p=Path(p);before=stamp(p);result=_digest(*before)
    if stamp(p)!=before:raise ValueError('Generated media changed during hashing')
    return result


def configured():
    exe=os.environ.get('SKELL_BLENDER','');root=os.environ.get('SKELL_BLENDER_TEMPLATES','')
    if not exe or not root:return None,{}
    binary=Path(exe);folder=Path(root)
    if not binary.is_absolute() or not binary.is_file() or not folder.is_absolute() or not folder.is_dir() or folder.is_symlink():return None,{}
    paths={p.stem:p.resolve() for p in sorted(folder.glob('*.blend'))[:64] if TEMPLATE.fullmatch(p.stem) and p.is_file() and not p.is_symlink() and p.stat().st_size<=MAX_BYTES}
    return binary.resolve(),paths


def catalog():return list(configured()[1])


def run(args,cancel,timeout,progress=lambda:None):
    with tempfile.TemporaryFile() as log:
        p=subprocess.Popen([str(a) for a in args],stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0) if os.name=='nt' else 0)
        try:
            end=time.monotonic()+timeout
            while p.poll() is None:
                cancel();progress()
                if time.monotonic()>end:raise TimeoutError('Blender take exceeded render time budget')
                time.sleep(.1)
            if p.returncode:
                log.seek(0,2);log.seek(max(0,log.tell()-1600));raise RuntimeError(log.read().decode('utf-8','replace'))
        finally:
            if p.poll() is None:p.kill();p.wait()


@lru_cache(maxsize=128)
def _streams(path,size,mtime,ctime,inode):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',path],timeout=20))['streams']


@lru_cache(maxsize=128)
def _clock(path,size,mtime,ctime,inode,frames,time_base):
    raw=subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_packets','-show_entries','packet=pts','-of','json',path],timeout=20)
    return len(raw)<=2_000_000 and canonical_pts(json.loads(raw)['packets'],time_base,frames)


def check(path,n,w,h):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=MAX_BYTES:raise ValueError('Invalid Blender take file')
    before=stamp(path)
    try:streams=_streams(*before);s=streams[0]
    except (subprocess.SubprocessError,KeyError,IndexError,ValueError) as exc:raise ValueError('Cannot probe Blender take') from exc
    if len(streams)!=1 or s.get('codec_type')!='video' or s.get('avg_frame_rate')!='30/1' or (s.get('width'),s.get('height'))!=(w,h) or int(s.get('nb_frames',0))!=n:raise ValueError('Generated take clock or dimensions mismatch')
    if not _clock(*before,n,s['time_base']):raise ValueError('Generated take presentation clock mismatch')
    if stamp(path)!=before:raise ValueError('Generated take changed during inspection')


def render(template,framing,n,fmt,seed,target,*,variant=1,cancel=lambda:None,progress=lambda n:None):
    exe,templates=configured()
    if template not in templates or not exe:raise ValueError('Choose an installed trusted Blender template')
    if framing not in ('wide','medium','close','detail') or type(n) is not int or not 24<=n<=180 or fmt not in FORMATS or type(seed) is not int or not 0<=seed<=999999 or type(variant) is not int or not 1<=variant<=3:raise ValueError('Invalid Blender shot settings')
    src=templates[template];version=digest(src);w,h=FORMATS[fmt];target=Path(target).absolute()
    device=device_policy(fmt,os.environ.get('SKELL_BLENDER_DEVICE','CPU'));device_names=[]
    if target.exists() or target.is_symlink():raise FileExistsError('Refusing to overwrite a Blender take')
    with tempfile.TemporaryDirectory(prefix='blender-take-',dir=target.parent) as td:
        root=Path(td);script=root/'render.py';script.write_text(SCRIPT,encoding='utf-8');frames=root/'frames';frames.mkdir()
        def count():progress(min(90,round(90*len(list(frames.glob('frame-*.png')))/n)))
        run([exe,'--background','--disable-autoexec','-t','2',src,'--python-exit-code','1','--python',script,'--',frames,framing,n,w,h,seed,variant,device],cancel,1800,count)
        if device!='CPU':
            proof=root/'cycles-device.txt'
            lines=proof.read_text(encoding='utf-8').splitlines() if proof.is_file() else []
            if not lines or lines[0]!=device or len(lines)<2 or not all(lines[1:]):raise RuntimeError('GPU device configuration proof missing')
            device_names=lines[1:]
        images=sorted(frames.glob('frame-*.png'))
        if len(images)!=n or any(p.is_symlink() or p.stat().st_size==0 or not re.fullmatch(r'frame-\d{4}\.png',p.name) for p in images):raise ValueError('Blender did not render the complete shot')
        numbers=[int(p.stem.split('-')[-1]) for p in images]
        if numbers!=list(range(numbers[0],numbers[0]+n)):raise ValueError('Blender returned a discontinuous frame sequence')
        if digest(src)!=version:raise ValueError('Blender template changed during render')
        # Rename to exact zero-based clock, independent of the template start frame.
        for i,p in enumerate(images):p.rename(root/f'image-{i:04d}.png')
        output=root/'take.mp4'
        run(['ffmpeg','-v','error','-nostdin','-y','-framerate','30','-start_number','0','-i',root/'image-%04d.png','-an','-c:v','libx264','-pix_fmt','yuv420p','-threads','2','-crf','18','-frames:v',n,'-video_track_timescale','30000','-movflags','+faststart',output],cancel,120)
        check(output,n,w,h);cancel();publish_staged(output,target);progress(100)
    return {'template':template,'template_sha256':version,'framing':framing,'frames':n,'width':w,'height':h,'seed':seed,'variant':variant,'engine':'workbench' if fmt=='preview' else 'cycles-cpu' if device=='CPU' else 'cycles-gpu',
            **({'cycles_device':device,'device_names':device_names} if device!='CPU' else {})}


def provider_spec(provider):
    if provider=='blender':return ID,set(FORMATS.values())
    if provider=='comfy':return re.compile(r'comfy-[a-f0-9]{16}'),{(640,360),(1280,720),(360,640),(720,1280),(512,512)}
    if provider=='talkinghead':return re.compile(r'talkinghead-[a-f0-9]{16}'),{(1280,720),(720,1280),(720,720)}
    if provider=='emblem':return re.compile(r'emblem-[a-f0-9]{16}'),{(640,360),(1280,720),(1920,1080)}
    raise ValueError('Unknown generated take provider')


def folder(project,provider='blender'):
    provider_spec(provider)
    root=Path(project).resolve(strict=True);p=root/('sequence-'+provider)
    if p.is_symlink() or (p.exists() and not p.is_dir()):raise ValueError('Invalid generated take folder')
    return p


def publish(project,video,settings,shot,references,*,provider='blender'):
    pattern,sizes=provider_spec(provider)
    n=settings['frames'];w=settings['width'];h=settings['height'];check(video,n,w,h)
    if (w,h) not in sizes or not 24<=n<=180:raise ValueError('Invalid generated take dimensions or duration')
    with LOCK:
        p=folder(project,provider);p.mkdir(exist_ok=True)
        if len([x for x in p.iterdir() if pattern.fullmatch(x.name)])>=MAX_TAKES:raise ValueError('Generated take budget exceeded')
        ident=provider+'-'+uuid.uuid4().hex[:16]
        with tempfile.TemporaryDirectory(prefix='.publish-',dir=p) as td:
            stage=Path(td)/ident;stage.mkdir();target=stage/'media.mp4';shutil.copyfile(video,target);check(target,n,w,h)
            record={'schema':1,'id':ident,'settings':settings,'shot':shot,'references':list(references),'sha256':digest(target)}
            (stage/'take.json').write_text(json.dumps(record,sort_keys=True,allow_nan=False),encoding='utf-8');os.rename(stage,p/ident)
        return ident


def assets(project,*,provider='blender'):
    pattern,sizes=provider_spec(provider)
    p=folder(project,provider);result={}
    if not p.exists():return result
    entries=sorted(x for x in p.iterdir() if pattern.fullmatch(x.name))
    if len(entries)>MAX_TAKES:raise ValueError('Blender take budget exceeded')
    for e in entries:
        result[e.name]=read_take(e,provider,sizes,digest,check)
    return result


def asset(project,asset_id,*,provider='blender'):
    pattern,sizes=provider_spec(provider)
    return find_take(folder(project,provider),asset_id,pattern,provider,sizes,digest,check)
