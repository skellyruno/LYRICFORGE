import numpy as np
import pytest
import wave
import studio_cinematic_music as m


def song():
    t=np.arange(16*16000)/16000;x=np.zeros_like(t)
    for j in range(32):
        at=j*8000;u=np.arange(1600)/16000
        x[at:at+len(u)]+=(.6 if j<16 else .25)*np.sin(2*np.pi*80*u)*np.exp(-45*u)
    x[128000:]+=.25*np.sin(2*np.pi*1800*t[128000:])
    return x.astype(np.float32)


def test_rhythm_and_structure():
    r=m.plan(song());assert r['frames']==480 and r['rhythm']['bpm']==pytest.approx(120,abs=3)
    assert r['rhythm']['confidence']>.22
    assert any(abs(s['start']-240)<=30 for s in r['sections'][1:])
    assert r==m.plan(song())
    assert r['shots'][0]['start']==0 and r['shots'][-1]['end']==480
    assert all(a['end']==b['start'] for a,b in zip(r['shots'],r['shots'][1:]))
    a=np.asarray(r['effect_frames']);assert a.shape==(480,4) and np.isfinite(a).all()
    assert a[:,0].max()<=1.061 and a[:,1].max()<=.15 and a[:,2].max()<=.08
    assert len(m.plan(song(),'abstract')['shots'])>len(r['shots'])


def test_silence_and_lyrics():
    r=m.plan(np.zeros(16000));assert r['rhythm']['bpm'] is None and len(r['sections'])==1
    assert r['effect_frames']==[[1.,0.,0.,0.]]*30
    r=m.plan(song(),lyrics=[{'start':10,'end':125,'text':'Original supplied line'}]);assert r['lyrics'][0]['end']==125
    assert all(s['review_lyric_split']==(10<s['end']<125) for s in r['shots'])
    with pytest.raises(ValueError):m.plan(song(),lyrics=[{'start':-1,'end':5,'text':'bad'}])
    with pytest.raises(ValueError):m.plan(np.array([np.nan]))


def test_real_offset_decode(tmp_path):
    p=tmp_path/'track.wav';x=song()
    with wave.open(str(p),'wb') as w:
        w.setparams((1,2,16000,len(x),'NONE','not compressed'));w.writeframes((x*32767).astype('<i2').tobytes())
    a={'score':{'path':p}};st={'layers':[{'id':'music','kind':'music','asset':'score','gain':1,'offset':30,'at':15,'length':300}]}
    old=p.read_bytes();r=m.sequence_plan(st,a,'music')
    assert r['timeline_start']==15 and r['source_offset']==30 and r['frames']==300 and p.read_bytes()==old
    with pytest.raises(ValueError):m.sequence_plan(st,a,'missing')


def test_safe_cutaway_batch():
    r=m.plan(song());r['timeline_start']=15
    st={'base':{'frames':495},'layers':[{'id':'production-1','kind':'visual','at':15,'length':135}], 'transitions':[]}
    assets={'source':{'duration':20,'has_video':True},'a':{'duration':20,'has_video':True,'approved_range':[60,240]},'b':{'duration':20,'has_video':True},'directed':{'duration':20,'has_video':True,'scene_direction':{'at':0}}}
    rows=m.cutaway_actions(r,st,assets);assert len(rows)==2
    assert all(x['layer']['at']>=150 and x['layer']['asset'] in ('a','b') for x in rows)
    assert rows[0]['layer']['id']=='production-2' and rows[0]['layer']['offset']==60
    for row in rows:
        x=row['layer'];keys=x['camera'];assert 2<=len(keys)<=8 and keys[0]['frame']==x['offset'] and keys[-1]['frame']==x['offset']+x['length']-1


@pytest.mark.parametrize('bpm',[60,72,90,100,110,120,128,140,150,160,175,180])
def test_fractional_tempo(bpm):
    x=np.zeros(16*16000,dtype=np.float32);t=np.arange(800)/16000
    for s in np.arange(.2,15.9,60/bpm):
        i=int(s*16000);x[i:i+800]+=.8*np.sin(2*np.pi*95*t)*np.exp(-60*t)
    r=m.plan(x)['rhythm'];assert r['bpm']==pytest.approx(bpm,abs=.3)


@pytest.mark.parametrize('bpm',[175,180])
def test_long_phase_and_silent_tail(bpm):
    x=np.zeros(180*16000,dtype=np.float32);t=np.arange(800)/16000
    starts=np.arange(.2,170,60/bpm)
    for s in starts:
        i=int(s*16000);x[i:i+800]+=.8*np.sin(2*np.pi*95*t)*np.exp(-60*t)
    r=m.plan(x)['rhythm'];assert len(r['beats'])==len(starts)
    assert max(abs(f/30-s) for f,s in zip(r['beats'],starts))<.05
    assert max(r['beats'])<170*30


def test_lrc_repeats_offset_and_excerpt():
    text='[ar:Original]\n[offset:100]\n[00:00.50][00:04.00]First\n[00:02.00]Second\n[00:06.00]'
    r=m.lrc_lines(text,150,30)
    assert r==[{'start':0,'end':33,'text':'First'},{'start':33,'end':93,'text':'Second'},{'start':93,'end':150,'text':'First'}]
    with pytest.raises(ValueError):m.lrc_lines('[00:01.00]one\n[00:01.00]two',90)
    with pytest.raises(ValueError):m.lrc_lines('[00:01.00]<00:01.05>word',90)


def test_quality_rank_and_finishing_keys():
    r=m.plan(song());r['timeline_start']=0
    state={'base':{'frames':480},'layers':[],'transitions':[]}
    assets={'a':{'duration':20,'has_video':True,'quality':.2},'b':{'duration':20,'has_video':True,'quality':.8,'approved_range':[60,240]},'c':{'duration':20,'has_video':True,'quality':.6}}
    def scan(a,n):return [(a['quality'],a['approved_range'][0])]
    rows=m.cutaway_actions(r,state,assets,quality_scan=scan,finish=True)
    assert len(rows)==2 and rows[0]['layer']['asset']=='b' and rows[0]['layer']['offset']==60
    assert all(x['layer']['asset']!='a' for x in rows)
    assert r['take_evidence'][0]['quality']==.8
    import studio_cinematic_effects as fx
    for x in rows:
        l=x['layer'];k=fx.validate(l['effects'],600);assert k[0]['frame']==l['offset'] and k[-1]['frame']==l['offset']+l['length']-1


def test_long_lyric_does_not_make_ungeneratable_shot():
    x=song()
    r=m.plan(x,lyrics=[{'start':0,'end':480,'text':'Long supplied lyric line'}])
    assert r['shots'][0]['start']==0 and r['shots'][-1]['end']==480
    assert all(24<=s['end']-s['start']<=180 for s in r['shots'])
    assert any(s['review_lyric_split'] for s in r['shots'])
