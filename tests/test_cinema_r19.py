import copy
import json
import os
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image
import studio_cinema_r19 as c
import studio_stage_scene as stage


def fixture():
    return {'schema':3,'template':'stage','frames':24,'fps':24,'stage':{
        'version':1,'duration':1.,'camera':{'yaw':0,'pitch':17,'distance':6.8,'fov':42,'orbit':180,'tx':0,'ty':1,'tz':0},
        'light':{'azimuth':35,'elevation':52,'power':4,'ambient':.8},
        'objects':[{'name':'Skell signal','shape':'box','x':1.05,'y':.75,'z':0,'size':.75,'rotation':25,'spin':270,'color':'#36ff17','metal':.76,'rough':.32}]}}


def test_audio():
    x=np.zeros(48000,dtype=np.float32)
    for at,f in [(.5,80),(1.3,1200),(2.1,5000)]:
        t=np.arange(1600)/16000;i=round(at*16000)
        x[i:i+1600]=.7*np.sin(2*np.pi*f*t)*np.exp(-t*30)
    a=c.audio_map(x)
    assert a==c.audio_map(x) and a['duration']==3
    assert all(len(v)==300 and all(0<=s<=1 for s in v) for v in a['envelopes'].values())
    for k,t in [('low',.5),('mid',1.3),('high',2.1)]:
        assert any(abs(s-t)<.04 for s,_ in a['onsets'][k])
    assert not any(c.audio_map(np.zeros(16000))['onsets'].values())
    with pytest.raises(ValueError):c.audio_map([np.nan])


def test_clock_and_blend():
    assert c.shutter_times(30,60,1,4,.5)==pytest.approx((.496875,.4989583333,.5010416667,.503125))
    assert c.shutter_times(0,60,1,1,1)==(0.,)
    assert min(c.shutter_times(0,60,1,8,1))==0
    a=np.zeros((2,2,3),np.uint8);b=np.full_like(a,255)
    assert np.all(c.blend([a,b])==186)
    assert np.array_equal(c.blend([b,b]),b)
    with pytest.raises(ValueError):c.shutter_times(0,60,1,3,.5)
    with pytest.raises(ValueError):c.blend([a,b[:1]])


def test_stage_integer_compatibility():
    s=fixture();old=copy.deepcopy(s)
    for i in range(s['frames']):
        assert stage.frame_values(s,i)==stage.time_values(s,i/24)
    assert stage.time_values(s,.01)!=stage.time_values(s,0)
    assert s==old
    with pytest.raises(ValueError):stage.time_values(s,-.1)


@pytest.mark.skipif(not os.getenv('SCENE_BACKEND'),reason='Native renderer not configured')
def test_real_60fps_shutter(tmp_path):
    s=fixture(); backend=os.environ['SCENE_BACKEND']
    a,b=tmp_path/'sharp.mp4',tmp_path/'shutter.mp4'
    for path,samples in [(a,1),(b,4)]:
        result=c.native_export(s,path,backend,width=640,height=360,fps=60,samples=samples,timeout=150)
        assert result['frames']==60 and result['fps']==60
    def frame(path):
        return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-ss','0.5','-i',str(path),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-']),dtype=np.uint8).reshape(360,640,3)
    x,y=frame(a),frame(b)
    assert x.std()>4 and y.std()>4 and np.any(x!=y)
    with pytest.raises(FileExistsError):c.native_export(s,a,backend)
    assert not list(tmp_path.glob('.cinema-*'))
    if os.getenv('SCENE_PROOF_DIR'):
        dest=Path(os.environ['SCENE_PROOF_DIR']);dest.mkdir(exist_ok=True)
        for path,img in [(a,x),(b,y)]:
            shutil.copyfile(path,dest/('r19-'+path.name))
            Image.fromarray(img).save(dest/('r19-'+path.stem+'.png'))
