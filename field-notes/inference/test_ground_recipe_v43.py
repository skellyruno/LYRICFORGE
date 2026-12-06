import subprocess
import cv2 as cv
import numpy as np
import pytest
from studio_mv_scene_render import render_recipe


class Ground:
    def infer(self, frame):
        h,w=frame.shape[:2];d=np.full((h,w),.4,np.float32);d[:h//5]=.1;d[:,4*w//5:]=.8
        return d


class Obstructed(Ground):
    def infer(self,frame):
        d=super().infer(frame);h,w=d.shape;d[round(h*.77):round(h*.87),round(w*.30):round(w*.65)]=.8
        return d


def test_ground_recipe_is_atomic(tmp_path):
    cv.setNumThreads(1)
    source=tmp_path/'source.mp4';asset=tmp_path/'art.png';out=tmp_path/'out.mp4'
    frame=np.full((180,320,3),100,np.uint8)
    subprocess.run(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','320x180','-r','24','-i','pipe:0','-c:v','libx264','-threads','1','-pix_fmt','yuv420p',str(source)],input=frame.tobytes()*6,check=True,timeout=30)
    art=np.zeros((80,60,4),np.uint8);art[4:76,4:56]=[160,160,160,255];assert cv.imwrite(str(asset),art)
    cfg=dict(mode='participant',asset=str(asset),motion=[[0,.45,.8,.40],[5,.45,.8,.40]],depth_anchor=[.20,.8],shadow=.5,light=0,ground_contact=True)
    recipe=dict(fps=24,frames=6,size=[320,180],sources={'base':str(source)},performance=[0,6,'base',0],layers={'base':cfg})
    original=source.read_bytes();report=render_recipe(recipe,out,depth_factory=Ground)
    assert report['frames']==6 and report['shots'][0]['ground_contact']['frames']==6
    assert report['shots'][0]['ground_contact']['min_foot_support']>=.55
    before=out.read_bytes()
    with pytest.raises(ValueError,match='contact support'):render_recipe(recipe,out,depth_factory=Obstructed)
    assert out.read_bytes()==before and source.read_bytes()==original
    cfg['ground_contact']=1
    with pytest.raises(ValueError,match='Ground contact'):render_recipe(recipe,out,depth_factory=Ground)
    assert out.read_bytes()==before
