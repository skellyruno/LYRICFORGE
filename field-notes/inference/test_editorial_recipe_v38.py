"""Actual scene-recipe export of editorial effects, using controlled pose input."""
import subprocess
import cv2 as cv
import numpy as np
import pytest
import studio_mv_scene_render as scene

@pytest.mark.parametrize('mode',['ghost','collage'])
def test_editorial_recipe(tmp_path,monkeypatch,mode):
    source=tmp_path/'source.mp4';output=tmp_path/'result.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=black:s=160x120:r=24:d=1,drawbox=x=30:y=25:w=35:h=70:color=white:t=fill','-c:v','libx264','-pix_fmt','yuv420p',str(source)],check=True,timeout=30)
    class Fake:
        def detect(self,frame,kind):return [{'region':[.18,.20,.24,.60]}]
        def probability(self,frame):return np.ones(frame.shape[:2],np.float32)
    def mask(frame,row,**kw):
        a=np.zeros(frame.shape[:2],np.float32);a[25:95,30:65]=1;return a
    monkeypatch.setattr(scene,'selected_subject',mask)
    cfg=dict(mode=mode,delay_frames=3)
    if mode=='ghost':cfg.update(region=[.18,.20,.24,.60],offset=.40,opacity=.7,refine_matte=False)
    recipe=dict(fps=24,frames=24,size=[160,120],sources={'a':str(source)},performance=[0,24,'a',0],layers={'a':cfg})
    report=scene.render_recipe(recipe,output,performer_factory=Fake)
    assert report['frames']==24 and report['shots'][0]['effect_frames']>0
    if mode=='ghost':
        assert report['shots'][0]['min_person_support']==1.
        class Unsupported(Fake):
            def probability(self,frame):return np.zeros(frame.shape[:2],np.float32)
        original=output.read_bytes()
        with pytest.raises(ValueError,match='independent person support'):scene.render_recipe(recipe,output,performer_factory=Unsupported)
        assert output.read_bytes()==original
    cap=cv.VideoCapture(str(output))
    try:
        cap.set(cv.CAP_PROP_POS_FRAMES,12);ok,f=cap.read();assert ok
        assert np.max(f[:,94:129])>50 if mode=='ghost' else np.mean(f[:,30:65])<150
    finally:cap.release()
    bad=tmp_path/'bad.mp4';cfg['delay_frames']=17
    with pytest.raises(ValueError):scene.render_recipe(recipe,bad,performer_factory=Fake)
    assert not bad.exists()
