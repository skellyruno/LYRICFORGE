"""Project-local immutable scene takes. Source settings are retained separately
from rendered media; changing settings produces a new take, never edits old shots.
"""
from pathlib import Path
import re, json, hashlib, shutil, tempfile, os, math, subprocess
from functools import lru_cache
import studio_scene_kit as kit
ID=re.compile(r'scene-[a-f0-9]{16}')
MAX_TAKES=24; MAX_BYTES=200*1024*1024
@lru_cache(maxsize=64)
def digest(path,size,mtime,ctime):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
    return h.hexdigest()
def sha(path):
    s=path.stat();return digest(str(path.resolve()),s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def folder(project):
    project=Path(project).resolve(strict=True);p=project/'sequence-scenes'
    if p.is_symlink() or (p.exists() and (not p.is_dir() or p.resolve().parent!=project)):raise ValueError('Invalid scene folder')
    return p
@lru_cache(maxsize=128)
def _media_info(p,size,mtime,ctime):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(p)],timeout=20))
def media_info(p):
    s=p.stat();return _media_info(str(p.resolve()),s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def check(p,settings,w,h):
    if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=MAX_BYTES:raise ValueError('Invalid scene video')
    info=media_info(p);streams=info['streams'];n=settings['frames'];fps=settings['fps']
    if len(streams)!=1 or streams[0]['codec_type']!='video' or (streams[0]['width'],streams[0]['height'])!=(w,h) or streams[0]['r_frame_rate']!=f'{fps}/1' or int(streams[0].get('nb_frames',0))!=n or abs(float(info['format']['duration'])-n/fps)>.002:raise ValueError('Scene media does not match its settings')
def directed_id(settings,width,height,direction):
    """Distinct immutable namespace, without changing any existing take IDs."""
    validate_direction(direction)
    if settings['schema']!=3:raise ValueError('Direction requires an editable stage')
    base=kit.scene_id(settings,width,height)
    return 'scene-'+hashlib.sha256((base+json.dumps(direction,sort_keys=True,separators=(',',':'))).encode()).hexdigest()[:16]

def validate_direction(d):
    if not isinstance(d,dict) or set(d)!={'version','layer','asset','at','offset','payload_sha256'} or type(d['version']) is not int or d['version']!=1:
        raise ValueError('Invalid scene direction')
    if any(not isinstance(d[k],str) or not re.fullmatch(r'[a-z0-9_-]{1,64}',d[k]) for k in ('layer','asset')):
        raise ValueError('Invalid direction source')
    if any(type(d[k]) is not int or not 0<=d[k]<=54000 for k in ('at','offset')) or not isinstance(d['payload_sha256'],str) or not re.fullmatch(r'[a-f0-9]{64}',d['payload_sha256']):
        raise ValueError('Invalid direction timing or digest')
    return d

def publish(project,settings,video,width,height,*,direction=None):
    """Register a locally generated take. Caller supplies an authorized local file."""
    kit.validate(settings);ident=kit.scene_id(settings,width,height) if direction is None else directed_id(settings,width,height,direction);p=folder(project);p.mkdir(exist_ok=True);dest=p/ident
    if dest.exists() or dest.is_symlink():raise FileExistsError('Scene take already exists')
    if len([x for x in p.iterdir() if ID.fullmatch(x.name)])>=MAX_TAKES:raise ValueError('Scene take budget exceeded')
    video=Path(video);check(video,settings,width,height)
    with tempfile.TemporaryDirectory(prefix='.stage-',dir=p) as td:
        stage=Path(td)/ident;stage.mkdir();target=stage/'media.mp4';shutil.copyfile(video,target);check(target,settings,width,height)
        record={'schema':1,'id':ident,'settings':settings,'width':width,'height':height,'sha256':sha(target)}
        if direction is not None:record.update(schema=2,direction=direction)
        (stage/'scene.json').write_text(json.dumps(record,sort_keys=True,indent=2),encoding='utf-8');os.rename(stage,dest)
    return ident

def assets(project):
    p=folder(project);out={}
    if not p.exists():return out
    entries=sorted(entry for entry in p.iterdir() if ID.fullmatch(entry.name))
    if len(entries)>MAX_TAKES:raise ValueError("Scene take budget exceeded")
    for entry in entries:
        if not ID.fullmatch(entry.name):continue
        if entry.is_symlink() or not entry.is_dir():raise ValueError('Invalid scene take path')
        meta=entry/'scene.json';video=entry/'media.mp4'
        if meta.is_symlink() or not meta.is_file() or meta.stat().st_size>65536 or video.is_symlink() or not video.is_file():raise ValueError('Missing scene take')
        r=json.loads(meta.read_text(encoding='utf-8'));s=kit.validate(r['settings']);w,h=r['width'],r['height']
        fields={'schema','id','settings','width','height','sha256'}
        if r.get('schema')==2:
            fields.add('direction');validate_direction(r.get('direction'))
            if s['schema']!=3:raise ValueError('Invalid directed stage')
        if set(r)!=fields or type(r['schema']) is not int or r['schema'] not in (1,2) or r['id']!=entry.name or (w,h) not in kit.FORMATS or not 0<video.stat().st_size<=MAX_BYTES or sha(video)!=r['sha256']:raise ValueError('Scene take changed or invalid')
        check(video,s,w,h)
        out[entry.name]={'path':video,'duration':s['frames']/s['fps'],'has_video':True,'has_audio':False,'music':False,'keywords':['cinematic scene',s['template']],'scene_template':s['template'],'scene_settings':s}
        if r['schema']==2:out[entry.name]['scene_direction']=r['direction']
        if len(out)>MAX_TAKES:raise ValueError('Scene take budget exceeded')
    return out
