import copy,json,os,struct,subprocess,wave
from pathlib import Path
import numpy as np
import pytest
import studio_scene_direction as direction
import studio_scene_kit as kit
import studio_scene_assets as registry
import studio_stage_scene as stage

def fixture(tmp_path):
    s=json.loads((kit.ROOT/'presets/crypt-overture.json').read_text())
    s['frames']=24;s['stage']['duration']=1.
    path=tmp_path/'track.wav';t=np.arange(48000)/16000
    x=np.zeros_like(t);x[16000:32000]=.5*np.sin(2*np.pi*80*t[16000:32000])
    with wave.open(str(path),'wb') as w:
        w.setparams((1,2,16000,len(x),'NONE','not compressed'));w.writeframes((x*32767).astype('<i2').tobytes())
    a={'music-test':{'path':path,'duration':3.,'has_audio':True}}
    st={'base':{'frames':90},'layers':[{'id':'score','asset':'music-test','kind':'music','gain':1.,'at':15,'offset':15,'length':60,'fade_in':0,'fade_out':0}]}
    return s,a,st

def test_selection_and_provenance(tmp_path):
    s,a,st=fixture(tmp_path);orig=copy.deepcopy(st)
    selected=direction.selection(st,a,s,'score',30)
    assert selected['offset']==30 and selected['length']==30
    p,d=direction.compile_direction(s,selected)
    assert len(p)==24*109*4 and p!=stage.payload(s) and st==orig
    assert direction.compile_direction(s,selected)==(p,d)
    assert registry.directed_id(s,640,360,d)!=kit.scene_id(s,640,360)
    with pytest.raises(ValueError):direction.selection(st,a,s,'score',0)
    with pytest.raises(ValueError):direction.selection(st,a,s,'score',60)
    with pytest.raises(ValueError):direction.selection(st,a,s,'unknown',30)
    with pytest.raises(RuntimeError,match='cancel'):direction.compile_direction(s,selected,cancel=lambda:(_ for _ in ()).throw(RuntimeError('cancel')))
    st['layers'][0]['gain']=0
    with pytest.raises(ValueError):direction.selection(st,a,s,'score',30)

@pytest.mark.skipif(not os.getenv('SCENE_BACKEND'),reason='Native backend required')
def test_silent_native_take_registry(tmp_path):
    s,a,st=fixture(tmp_path);p,d=direction.compile_direction(s,direction.selection(st,a,s,'score',30))
    video=tmp_path/'directed.mp4';normal=tmp_path/'normal.mp4'
    kit.render(s,video,backend=os.environ['SCENE_BACKEND'],width=640,height=360,stage_payload=p)
    kit.render(s,normal,backend=os.environ['SCENE_BACKEND'],width=640,height=360)
    x=registry.publish(tmp_path,s,video,640,360,direction=d);y=registry.publish(tmp_path,s,normal,640,360)
    assert x!=y
    assets=registry.assets(tmp_path);assert assets[x]['scene_direction']==d and not assets[x]['has_audio'] and 'scene_direction' not in assets[y]
    assert assets[x]['scene_settings']==s
    assert registry.sha(video)!=registry.sha(normal)
    with pytest.raises(FileExistsError):registry.publish(tmp_path,s,video,640,360,direction=d)
