import subprocess,wave
import numpy as np
import pytest
import studio_cinematic_board as b
import studio_portrait_performance as p

@pytest.fixture
def case(tmp_path):
    picture=tmp_path/'picture.mp4';audio=tmp_path/'voice.wav'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=30:d=3','-c:v','libx264','-threads','1',str(picture)],check=True)
    t=np.arange(5*48000)/48000
    data=(12000*np.sin(2*np.pi*440*t)*(t>=1.5)*(t<2.5)).astype('<i2')
    with wave.open(str(audio),'wb') as w:w.setparams((1,2,48000,len(data),'NONE','not compressed'));w.writeframes(data.tobytes())
    assets={'pic':{'path':picture,'duration':3.,'has_video':True},'voice':{'path':audio,'duration':5.,'has_audio':True}}
    layer={'id':'vocal','kind':'stem','asset':'voice','at':30,'offset':30,'length':90,'gain':1,'fade_in':0,'fade_out':0,'duck':False}
    state={'layers':[layer]};saved=b.new_board();saved['soundtrack']=b.soundtrack(state,assets,'vocal');saved['references']=[{'id':'lead','kind':'character','asset':'pic','offset':15,'length':1,'version':b.asset_version(assets,'pic',15,1)}];saved['shots']=[{'id':1,'start':15,'end':45,'references':['lead'],'takes':[],'selected':None}]
    return state,assets,saved

def test_exact_nonzero_clock(case,tmp_path):
    state,assets,saved=case;plan=p.plan(state,assets,saved,1,'lead','vocal');assert (plan['at'],plan['audio_offset'],plan['frames'])==(45,45,30)
    folder=tmp_path/'prepared';folder.mkdir();face,audio=p.prepare(plan,folder);assert face.is_file()
    with wave.open(str(audio),'rb') as w:data=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2');assert len(data)==48000
    expected=(12000*np.sin(2*np.pi*440*np.arange(48000)/48000)).astype('<i2');assert np.corrcoef(data,expected)[0,1]>.999
    with assets['voice']['path'].open('ab') as f:f.write(b'changed')
    with pytest.raises(ValueError,match='changed'):p.unchanged(plan)

def test_coverage_and_assignment(case):
    state,assets,saved=case
    with pytest.raises(ValueError,match='assigned'):p.plan(state,assets,saved,1,'missing','vocal')
    state['layers'].append({**state['layers'][0],'id':'short','at':46})
    with pytest.raises(ValueError,match='cover'):p.plan(state,assets,saved,1,'lead','short')
    state['layers'].append({**state['layers'][0],'id':'muted','gain':0})
    with pytest.raises(ValueError,match='audible'):p.plan(state,assets,saved,1,'lead','muted')
