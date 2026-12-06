import subprocess
import wave
import numpy as np
import pytest
import studio_sequence_vocal as v


def fixture(tmp_path):
    p=tmp_path/'vocals.wav';sr=48000
    t=np.arange(sr*4)/sr;x=np.where(t<1,np.sin(2*np.pi*440*t),np.sin(2*np.pi*880*t))*.3
    with wave.open(str(p),'wb') as w:
        w.setparams((1,2,sr,len(x),'NONE','not compressed'));w.writeframes((x*32767).astype('<i2').tobytes())
    s={'layers':[{'id':'vox','asset':'vocals','kind':'stem','at':60,'offset':30,'length':90,'gain':1}]};a={'vocals':{'path':p,'duration':4.,'has_audio':True}}
    return s,a


def recognized(p,d,cancel):
    with wave.open(str(p),'rb') as w:
        assert w.getframerate()==16000 and w.getnframes()==48000
        x=np.frombuffer(w.readframes(w.getnframes()),'<i2')
    freq=np.fft.rfftfreq(len(x),1/16000)[np.argmax(np.abs(np.fft.rfft(x)))]
    assert abs(freq-880)<1
    return [{'words':[{'text':'Lead','start':.1,'end':.6,'probability':.9},{'text':'voice','start':.8,'end':1.1,'probability':.8}]}]


def test_exact_excerpt_timing_and_reconciliation(tmp_path):
    s,a=fixture(tmp_path);r=v.review(s,a,'vox','Lead voice!',recognized)
    assert r['matched'] and r['words']==[{'text':'Lead','start':2.1,'end':2.6},{'text':'voice!','start':2.8,'end':3.1}]
    assert r['lyrics']==[{'start':3,'end':33,'text':'Lead voice!'}]
    assert r['source_offset']==30 and r['timeline_start']==60
    bad=v.review(s,a,'vox','Lead other',recognized)
    assert not bad['matched'] and bad['words']==[] and bad['lyrics']==[] and bad['recognized_text']=='Lead voice'
    draft=v.review(s,a,'vox','',recognized);assert len(draft['words'])==2 and not draft['matched'] and not draft['authored']


def test_weak_match_and_changed_source(tmp_path):
    s,a=fixture(tmp_path)
    def weak(p,d,c):
        rows=recognized(p,d,c);rows[0]['words'][1]['probability']=.1;return rows
    r=v.review(s,a,'vox','Lead voice',weak);assert r['low_confidence']==1 and not r['words']
    def changed(p,d,c):
        rows=recognized(p,d,c);a['vocals']['path'].write_bytes(b'changed');return rows
    with pytest.raises(ValueError,match='changed'):v.review(s,a,'vox','',changed)
