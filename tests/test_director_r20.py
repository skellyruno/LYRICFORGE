import copy
import json
import os
from pathlib import Path
import subprocess
import wave
import numpy as np
import pytest
import studio_director_r20 as d
import studio_cinema_r19 as c
import studio_stage_scene as stage


def fixture(seconds=9):
    rate=16000; t=np.arange(rate*seconds)/rate; x=.06*np.sin(2*np.pi*110*t)
    for k in range(seconds*2):
        start=k*rate//2; u=np.arange(1600)/rate
        x[start:start+len(u)]+=.55*np.sin(2*np.pi*(65*u+70*u*u))*np.exp(-35*u)
        start+=rate//4; x[start:start+len(u)]+=.14*np.sin(2*np.pi*1700*u)*np.exp(-45*u)
    return x.astype(np.float32)


def scene(seconds=9):
    return {'schema':3,'template':'stage','frames':24*seconds,'fps':24,'stage':{
      'version':1,'duration':seconds,'camera':{'yaw':12,'pitch':18,'distance':8.2,'fov':39,'orbit':28,'tx':0,'ty':1.3,'tz':0},
      'light':{'azimuth':42,'elevation':48,'power':5.5,'ambient':.7},
      'objects':[{'name':'Core','shape':'sphere','x':0,'y':1.35,'z':0,'size':.78,'rotation':0,'spin':0,'color':'#36ff17','metal':.74,'rough':.24}]}}


def test_semantic_rank():
    assert [i for i,_ in d.visual_rank([1,0],[0,1],[[1,0],[0,1],[1,1]])]==[2,0,1]
    assert d.visual_rank([1,0],[0,1],[[1,0],[0,1]],text_weight=1)[0][0]==1
    with pytest.raises(ValueError): d.visual_rank([0,0],[1,0],[[1,0]])
    with pytest.raises(ValueError): d.visual_rank([1,0],[1,0],[[1,np.nan]])


def test_score_and_seek():
    f=c.audio_map(fixture()); s=d.Score(f); q=scene(); original=copy.deepcopy(q)
    assert s.sections[0]['start']==0 and s.sections[-1]['end']==270
    assert len(s.sections)==3 and all(a['end']==b['start'] for a,b in zip(s.sections,s.sections[1:]))
    times=[.5,8.,3.,0.,.5]; result=[s.values(q,t) for t in times]
    assert result[0]==result[-1] and q==original
    assert result[0]!=stage.time_values(q,.5)
    assert s.at(.5)['low_hit']>.7
    bad=copy.deepcopy(f);bad['envelopes']['low'][0]=float('nan')
    with pytest.raises(ValueError): d.Score(bad)


@pytest.mark.skipif(not os.getenv('SCENE_BACKEND'),reason='Native renderer not configured')
def test_native_directed_audio(tmp_path):
    audio=tmp_path/'source.wav'; output=tmp_path/'directed.mp4'; x=fixture(1)
    with wave.open(str(audio),'wb') as w:
        w.setparams((1,2,16000,len(x),'NONE','not compressed'));w.writeframes((x*32767).astype('<i2').tobytes())
    original=audio.read_bytes(); r=d.render(scene(1),audio,output,os.environ['SCENE_BACKEND'],fps=30,samples=2)
    assert r['frames']==30 and audio.read_bytes()==original
    with pytest.raises(FileExistsError): d.render(scene(1),audio,output,os.environ['SCENE_BACKEND'])
    assert not list(tmp_path.glob('.director-*'))
