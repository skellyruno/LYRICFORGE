import cv2 as cv
import numpy as np
import pytest
import subprocess
from studio_mv_participant_track import tracked_motion
from studio_mv_participant import Participant


def test_camera_motion_translation_and_cut(tmp_path):
    cv.setNumThreads(2);rng=np.random.default_rng(17);base=rng.integers(0,255,(120,160,3),dtype=np.uint8)
    for cut in (False,True):
        path=tmp_path/('cut.mp4' if cut else 'moving.mp4');frames=[]
        for i in range(12):
            f=cv.warpAffine(base,np.float32([[1,0,i],[0,1,0]]),(160,120),borderMode=cv.BORDER_REFLECT_101)
            if cut and i>=6:f=np.zeros_like(f)
            frames.append(f.tobytes())
        subprocess.run(['ffmpeg','-v','error','-y','-f','rawvideo','-pixel_format','bgr24','-video_size','160x120','-framerate','24','-i','pipe:0','-c:v','libx264','-pix_fmt','yuv420p',str(path)],input=b''.join(frames),check=True,timeout=30)
        keys=[[0,.4,.6,.3],[11,.45,.6,.3]]
        if cut:
            with pytest.raises(ValueError,match='Track lost'):tracked_motion(path,0,12,24,[.15,.15,.65,.65],keys,[.35,.55])
        else:
            out,stats=tracked_motion(path,0,12,24,[.15,.15,.65,.65],keys,[.35,.55]);assert len(out)==12
            assert abs(out[-1][0][0]-(.45+11/160))<.01 and abs(out[-1][1][0]-(.35+11/160))<.01 and abs(out[-1][0][2]-.3)<.01
            assert stats['min_track_confidence']>=.65
            with pytest.raises(ValueError,match='inside participant'):tracked_motion(path,0,12,24,[.15,.15,.65,.65],keys,[.99,.99])


def test_roi_unchanged_outside_and_shadow_support():
    cv.setNumThreads(2);rng=np.random.default_rng(22);f=rng.integers(0,256,(1080,1920,3),dtype=np.uint8);d=np.tile(np.linspace(0,1,1920,dtype=np.float32),(1080,1));a=np.zeros((400,200,4),np.uint8);a[10:-10,10:-10]=[40,100,200,255]
    p=Participant();out,m=p.render(f,d,a,(.45,.85,.35),(.49,.75),shadow=.25)
    assert np.array_equal(out[:300],f[:300]) and np.array_equal(out[:,:300],f[:,:300]);assert abs(m['contact_support']-.54450078)<1e-5
    zero,_=Participant().render(f,d,a,(.45,.85,.35),(.49,.75),shadow=.6,opacity=0);assert np.array_equal(zero,f)


class DepthFixture:
    def infer(self,frame):
        h,w=frame.shape[:2];d=np.full((h,w),.4,np.float32);d[:h//6]=.1
        d[h//3:3*h//4,w//2:5*w//8]=.9
        return d


def test_camera_recipe_atomic(tmp_path):
    from studio_mv_scene_render import render_recipe
    cv.setNumThreads(2);rng=np.random.default_rng(28);base=rng.integers(65,180,(120,160,3),dtype=np.uint8)
    for cut in (False,True):
        path=tmp_path/('cut.mp4' if cut else 'moving.mp4');frames=[]
        for i in range(12):
            f=cv.warpAffine(base,np.float32([[1,0,i],[0,1,0]]),(160,120),borderMode=cv.BORDER_REFLECT_101)
            if cut and i>=6:f=np.zeros_like(f)
            frames.append(f.tobytes())
        subprocess.run(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-video_size','160x120','-framerate','24','-i','pipe:0','-c:v','libx264','-pix_fmt','yuv420p',str(path)],input=b''.join(frames),check=True,timeout=30)
    art=np.zeros((64,48,4),np.uint8);art[8:56,8:32]=(25,30,230,255);asset=tmp_path/'sprite.png';assert cv.imwrite(str(asset),art)
    cfg={'mode':'participant','asset':str(asset),'motion':[[0,.35,.7,.3],[11,.4,.7,.3]],'depth_anchor':[.25,.7],'track_region':[.15,.15,.65,.65],'light':0}
    recipe={'fps':24,'frames':12,'size':[160,120],'sources':{'p':str(tmp_path/'moving.mp4')},'performance':[0,12,'p',0],'layers':{'p':cfg}}
    output=tmp_path/'preview.mp4';report=render_recipe(recipe,output,depth_factory=DepthFixture)
    assert report['frames']==12 and report['shots'][0]['min_track_confidence']>=.65
    before=output.read_bytes();recipe['sources']['p']=str(tmp_path/'cut.mp4')
    with pytest.raises(ValueError,match='Track lost'):render_recipe(recipe,output,depth_factory=DepthFixture)
    assert output.read_bytes()==before
