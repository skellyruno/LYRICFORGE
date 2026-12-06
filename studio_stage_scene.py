"""Strict R17 stage draft to fixed native uniform payload. No user GLSL or media paths."""
import math
import re
import struct
import subprocess
import os
from pathlib import Path
from functools import lru_cache

CAMERA={'yaw':(-180,180),'pitch':(-5,80),'distance':(2,16),'fov':(25,75),'orbit':(-360,360),'tx':(-5,5),'ty':(0,5),'tz':(-5,5)}
LIGHT={'azimuth':(-180,180),'elevation':(10,85),'power':(0,12),'ambient':(0,2)}
OBJECT={'x':(-5,5),'y':(.05,5),'z':(-5,5),'size':(.1,2),'rotation':(-360,360),'spin':(-360,360),'metal':(0,1),'rough':(.08,1)}
def _num(v,lo,hi):
    return type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi

def _fields(v,fields,extra=()):
    return isinstance(v,dict) and set(v)==set(fields)|set(extra) and all(_num(v[k],*r) for k,r in fields.items())

def validate(scene):
    if not isinstance(scene,dict) or set(scene)!={'schema','template','frames','fps','stage'} or type(scene['schema']) is not int or scene['schema']!=3 or scene['template']!='stage':
        raise ValueError('Invalid editable scene')
    d=scene['stage'];fps=scene['fps']
    if type(fps) is not int or fps not in (24,30) or type(scene['frames']) is not int:
        raise ValueError('Invalid stage clock')
    if not isinstance(d,dict) or set(d)!={'version','duration','camera','light','objects'} or type(d['version']) is not int or d['version']!=1 or not _num(d['duration'],1,20) or scene['frames']!=math.floor(d['duration']*fps+.5):
        raise ValueError('Invalid stage duration or version')
    if not _fields(d['camera'],CAMERA) or not _fields(d['light'],LIGHT) or not isinstance(d['objects'],list) or not 1<=len(d['objects'])<=8:
        raise ValueError('Invalid stage camera, lights or object count')
    for o in d['objects']:
        if not _fields(o,OBJECT,('name','shape','color')) or not isinstance(o['name'],str) or not o['name'].strip() or len(o['name'])>32 or o['shape'] not in ('sphere','box') or not isinstance(o['color'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',o['color']):
            raise ValueError('Invalid stage object')
    return scene

def _linear(x):
    return x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4

def frame_values(scene,frame):
    validate(scene)
    if type(frame) is not int or not 0<=frame<scene['frames']:raise ValueError('Frame outside scene')
    return time_values(scene, frame/scene['fps'])

def time_values(scene, seconds):
    """Evaluate the existing stage at an arbitrary time; frame API stays unchanged."""
    validate(scene)
    if not _num(seconds,0,scene['frames']/scene['fps']):raise ValueError('Time outside scene')
    d=scene['stage'];c=d['camera'];l=d['light'];ratio=seconds/d['duration']
    rad=math.radians;y=rad(c['yaw']+c['orbit']*ratio);p=rad(c['pitch']);az=rad(l['azimuth']);el=rad(l['elevation'])
    target=[c['tx'],c['ty'],c['tz']]
    eye=[target[0]+c['distance']*math.sin(y)*math.cos(p),target[1]+c['distance']*math.sin(p),target[2]+c['distance']*math.cos(y)*math.cos(p)]
    light=[math.sin(az)*math.cos(el),math.sin(el),math.cos(az)*math.cos(el)]
    pos=[0.]*32;mat=[0.]*32;shape=[0.]*32
    for i,o in enumerate(d['objects']):
        pos[i*4:i*4+4]=[o['x'],o['y'],o['z'],o['size']]
        mat[i*4:i*4+4]=[_linear(int(o['color'][k:k+2],16)/255) for k in (1,3,5)]+[o['metal']]
        shape[i*4:i*4+4]=[1. if o['shape']=='box' else 0.,rad(o['rotation']+o['spin']*ratio),o['rough'],0.]
    return eye+target+light+[rad(c['fov']),l['power'],l['ambient'],len(d['objects'])]+pos+mat+shape

def payload(scene):
    validate(scene)
    return b''.join(struct.pack('=109f',*frame_values(scene,i)) for i in range(scene['frames']))

@lru_cache(maxsize=8)
def _supports(path,size,mtime):
    options={'creationflags':getattr(subprocess,'CREATE_NO_WINDOW',0)} if os.name=='nt' else {}
    try:r=subprocess.run([path,'--stage-probe'],capture_output=True,timeout=5,**options)
    except (OSError,subprocess.TimeoutExpired):return False
    return r.returncode==0 and r.stdout.strip()==b'SKELL_STAGE_V1'

def supported(backend):
    if backend is None:return False
    p=Path(backend).resolve(strict=True);st=p.stat()
    return _supports(str(p),st.st_size,st.st_mtime_ns)
