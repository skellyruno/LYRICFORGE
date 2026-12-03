import copy
import wave
import numpy as np
import pytest
import studio_stem_direction as s
import studio_cinematic_assembly as assembly


def test_switching_and_silence():
    a=np.zeros((2,240));a[0,:120]=1;a[1,120:210]=1
    rows=s.schedule(list(range(15,240,15)),a,2)
    assert rows==[{'start':0,'end':120,'pair':0},{'start':120,'end':240,'pair':1}]
    assert len(s.schedule(list(range(1,18000)),np.ones((2,18000)),1))==1
    with pytest.raises(ValueError):s.schedule([],np.array([[float('nan')],[0.]]))


def write(path,x):
    with wave.open(str(path),'wb') as w:
        w.setparams((1,2,16000,len(x),'NONE','not compressed'));w.writeframes((x*32767).astype('<i2').tobytes())


def fixture(tmp_path):
    n=16*16000;t=np.arange(n)/16000;beat=np.zeros(n)
    for i in range(32):
        p=i*8000;u=np.arange(1600)/16000;beat[p:p+1600]=.5*np.sin(2*np.pi*80*u)*np.exp(-45*u)
    first=.3*np.sin(2*np.pi*400*t)*(t<8);second=.12*np.sin(2*np.pi*1200*t)*(t>=8)
    assets={}
    for k,x in [('mix',beat),('vox',first),('drums',second)]:
        p=tmp_path/(k+'.wav');write(p,np.r_[np.zeros(16000),x,np.zeros(16000)])
        assets[k]={'path':p,'duration':18,'has_audio':True}
    for k in ['source','cam-a','cam-b']:
        p=tmp_path/(k+'.mp4');p.write_bytes(b'picture fixture');assets[k]={'path':p,'duration':18,'has_video':True}
    st={'base':{'fps':30,'frames':540,'pieces':[{'asset':'source','start':0,'length':540,'audio':None,'audio_start':0}],'changes':[]},'layers':[{'id':'score','kind':'music','asset':'mix','at':30,'offset':30,'length':480,'gain':1}], 'transitions':[]}
    pairs=[{'stem':'vox','stem_offset':30,'camera':'cam-a','camera_offset':30},{'stem':'drums','stem_offset':30,'camera':'cam-b','camera_offset':60}]
    return assets,st,pairs


def test_real_audio_decode_and_assembly(tmp_path):
    a,st,p=fixture(tmp_path);old=copy.deepcopy(st)
    r=s.plan(st,a,'score',p,2);assert r['rhythm']['bpm']==pytest.approx(120,abs=.3)
    assert r==s.plan(st,a,'score',p,2)
    assert r['shots'][0]['camera']=='cam-a' and r['shots'][-1]['camera']=='cam-b'
    assert abs(r['shots'][-1]['start']-240)<=30
    edits=r['action']['edits'];assert edits[0]['at']==30 and edits[-1]['offset']==60+r['shots'][-1]['start']
    s.verify_versions(a,r['action']['versions'],edits)
    b=assembly.assemble(st['base'],st['layers'],st['transitions'],a,edits);assert b['frames']==540 and st==old
    a['cam-b']['path'].write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):s.verify_versions(a,r['action']['versions'],edits)


def test_invalid_coverage_and_duplicates(tmp_path):
    a,st,p=fixture(tmp_path)
    with pytest.raises(ValueError):s.plan(st,a,'score',[p[0],p[0]])
    with pytest.raises(ValueError):s.plan(st,a,'score',[p[0],{**p[1],'camera_offset':61}])
    a['cam-b']['approved_range']=(61,540)
    with pytest.raises(ValueError):s.plan(st,a,'score',p)
