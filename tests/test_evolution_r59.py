import copy, subprocess
import cv2 as cv
import numpy as np
import pytest
from studio_evolution import Direction,Matte,MODES,config,render_variants
import studio_sequence as seq
import studio_sequence_render as renderer


def fixture(tmp_path):
    p=tmp_path/'source.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=160x90:r=30:d=4','-f','lavfi','-i','sine=f=440:r=48000:d=4','-c:v','libx264','-threads','1','-c:a','aac','-video_track_timescale','30000','-movie_timescale','48000',str(p)],check=True)
    return {'source':{'path':p,'duration':4.,'has_audio':True,'has_video':True}}


def test_canvas_all_frames_and_seed():
    f=np.full((90,160,3),40,np.uint8);m=np.zeros(f.shape[:2],np.float32);m[10:80,65:95]=1
    for mode in MODES:
        e=Direction(dict(mode=mode,seed=59,heading='SKELLY'),160,90,120)
        for i in range(120):
            out=e.frame(f,m,i);assert out.shape==f.shape and out.dtype==np.uint8
        assert e.report()['matte_frames']==120
    with pytest.raises(ValueError):config({'mode':'violet_editorial','strength':float('nan')})
    with pytest.raises(ValueError):config({'mode':'violet_editorial','region':[.5,0,.6,1]})


def test_matte_rejects_competing_components_and_resets():
    class Model:
        def probability(self,f):
            h,w=f.shape[:2];p=np.zeros((h,w),np.float32);p[h//4:3*h//4,w//8:w//3]=.99;p[h//4:3*h//4,2*w//3:7*w//8]=.99;return p
    tracker=Matte(Model(),[0,0,1,1]);a=np.full((90,160,3),10,np.uint8)
    assert tracker.update(a).max()==0 and tracker.rejected==1
    tracker.update(np.full_like(a,240));assert tracker.cuts==1 and tracker.rejected==2


def test_shared_render_actual_canonical_source(tmp_path,monkeypatch):
    monkeypatch.delenv('SKELLYMOTION_PERFORMER_MODELS',raising=False)
    a=fixture(tmp_path);out=[({'mode':m,'subject':False},tmp_path/(m+'.mp4')) for m in sorted(MODES)]
    rows=render_variants(a['source']['path'],15,48,out,160,90)
    assert len(rows)==4 and all(r['frames']==48 and r['matte_frames']==0 for r in rows)
    assert all(p.stat().st_size>1000 for _,p in out)
    assert len({p.read_bytes() for _,p in out})==4


def test_actual_sequence_editorial_save_and_render(tmp_path,monkeypatch):
    monkeypatch.delenv('SKELLYMOTION_PERFORMER_MODELS',raising=False)
    a=fixture(tmp_path);store=seq.Store(tmp_path,a);original=store.snapshot(0)
    action={'op':'put','layer':{'id':'ritual','kind':'editorial','mode':'nocturnal_ritual','at':24,'length':72,'heading':'SKELLY','strength':.8,'seed':59,'subject':False}}
    result=store.mutate(0,action);state=store.snapshot(1);assert state['base']==original['base'] and state['layers'][0]['heading']=='SKELLY'
    out=tmp_path/'sequence.mp4';r=renderer.render(state,a,out,width=160,height=90)
    assert r['review']['frames']==120 and r['review']['audio_packet_clock_verified'] and r['editorial'][0]['mode']=='nocturnal_ritual'
    store.mutate(1,{'op':'undo'});assert store.snapshot(2)==original
