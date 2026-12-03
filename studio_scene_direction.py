"""R21: trusted project soundtrack selection and native directed stage compilation."""
import hashlib
import os
import time
import subprocess
import struct
from pathlib import Path
import numpy as np
import studio_cinema_r19 as cinema
from studio_director_r20 import Score
import studio_stage_scene as stage

def selection(state,assets,scene,layer_id,at):
    stage.validate(scene)
    if type(at) is not int or at<0 or scene['frames']*30%scene['fps']:
        raise ValueError('Use a stage duration exactly aligned to the 30 fps timeline')
    length=scene['frames']*30//scene['fps']
    layers=[x for x in state['layers'] if x['id']==layer_id and x['kind'] in ('music','stem') and x['gain']>0]
    if len(layers)!=1:raise ValueError('Choose a non-muted music or stem layer')
    x=layers[0]
    if at<x['at'] or at+length>min(state['base']['frames'],x['at']+x['length']):
        raise ValueError('The music layer must cover the whole stage at the chosen timeline start')
    asset=assets[x['asset']]
    if not asset.get('has_audio'):raise ValueError('Missing soundtrack')
    path=Path(asset['path'])
    if not path.is_file() or path.is_symlink():raise ValueError('Invalid soundtrack')
    offset=x['offset']+at-x['at']
    if (offset+length)/30>float(asset['duration'])+.002:raise ValueError('Soundtrack source range exceeds media')
    return dict(path=path.resolve(),layer=x['id'],asset=x['asset'],at=at,offset=offset,
                length=length,relative=at-x['at'],layer_length=x['length'],fade_in=x['fade_in'],fade_out=x['fade_out'])

def compile_direction(scene,selected,*,cancel=None):
    stage.validate(scene)
    if cancel:cancel()
    path=selected['path'];before=path.stat()
    duration=selected['length']/30
    options={'creationflags':getattr(subprocess,'CREATE_NO_WINDOW',0)} if os.name=='nt' else {}
    command=['ffmpeg','-v','error','-nostdin','-ss',f"{selected['offset']/30:.9f}",'-i',str(path),'-t',f'{duration:.9f}','-map','0:a:0','-vn','-ac','1','-ar','16000','-f','f32le','-']
    with subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,**options) as proc:
        deadline=time.monotonic()+45
        try:
            while True:
                if cancel:cancel()
                if time.monotonic()>deadline:raise TimeoutError('Soundtrack analysis timed out')
                try:raw,err=proc.communicate(timeout=.2);break
                except subprocess.TimeoutExpired:continue
            if proc.returncode:raise ValueError('Soundtrack decode failed: '+err.decode(errors='replace')[-300:])
        finally:
            if proc.poll() is None:proc.kill();proc.communicate()
    if cancel:cancel()
    after=path.stat()
    if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino):raise ValueError('Soundtrack changed during analysis')
    x=np.frombuffer(raw,dtype='<f4')
    expected=round(duration*16000)
    if abs(len(x)-expected)>320:raise ValueError('Soundtrack decoded shorter than its timeline range')
    x=np.pad(x[:expected],(0,max(0,expected-len(x))))
    # Match the selected source range and its authored fades; mix-dependent ducking is not modeled.
    layer_frames=selected['relative']+np.arange(len(x),dtype=np.float64)*30/16000
    fade=np.ones(len(x))
    if selected['fade_in']:fade=np.minimum(fade,layer_frames/selected['fade_in'])
    if selected['fade_out']:fade=np.minimum(fade,(selected['layer_length']-layer_frames)/selected['fade_out'])
    x=(x*np.clip(fade,0,1)).astype(np.float32)
    if not np.isfinite(x).all() or np.max(np.abs(x))<1e-5:raise ValueError('Selected audio range is silent')
    score=Score(cinema.audio_map(x),scene['fps'])
    payload=b''.join(struct.pack('=109f',*score.values(scene,i/scene['fps'])) for i in range(scene['frames']))
    if cancel:cancel()
    direction={k:selected[k] for k in ('layer','asset','at','offset')}
    direction.update(version=1,payload_sha256=hashlib.sha256(payload).hexdigest())
    return payload,direction
