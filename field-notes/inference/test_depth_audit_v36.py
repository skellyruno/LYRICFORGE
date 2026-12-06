import pytest
from studio_mv_depth_audit import audit_participant_depth


def test_depth_audit_preserves_warnings():
    r=audit_participant_depth([.6,.4,.41],[1,1,.91],[.8,.79,.6])
    assert r['depth_warning_frames']==1 and r['warnings'][0]['frame']==1
    assert r['warnings'][0]['visible_fraction_step']==0
    assert r['max_visibility_step']==pytest.approx(.09) and r['max_contact_support_step']==pytest.approx(.19)
    assert r['max_depth_step']==pytest.approx(.2)
    with pytest.raises(ValueError):audit_participant_depth([.4,.5],[1],[.8,.8])
    with pytest.raises(ValueError):audit_participant_depth([float('nan')],[1],[1])


def test_depth_audit_recipe(tmp_path):
    import cv2 as cv,numpy as np,subprocess
    from studio_mv_scene_render import render_recipe
    source=tmp_path/'source.mp4';out=tmp_path/'render.mp4';art=tmp_path/'art.png'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=gray:size=320x180:rate=30','-frames:v','8','-an','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(source)],check=True,timeout=30)
    cv.imwrite(str(art),np.full((60,40,4),255,np.uint8))
    class Depth:
        def __init__(self):self.i=0
        def infer(self,frame):
            h,w=frame.shape[:2];d=np.full((h,w),.6 if self.i<4 else .4,np.float32);d[:30]=0;d[:,3*w//4:]=1;self.i+=1;return d
    r=render_recipe(dict(fps=30,frames=8,size=[320,180],sources={'base':str(source)},performance=[0,8,'base',0],layers={'base':dict(mode='participant',asset=str(art),motion=[[0,.4,.8,.4],[7,.4,.8,.4]],depth_anchor=[.4,.7],shadow=.2)}),out,depth_factory=Depth)
    a=r['shots'][0]['depth_audit'];assert a['frames']==8 and a['depth_warning_frames']==1 and a['warnings'][0]['frame']==4
    assert a['max_visibility_step']<1e-5 and a['max_depth_step']==pytest.approx(.2,abs=1e-5)
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(out),'-f','null','-'],check=True,timeout=30)
