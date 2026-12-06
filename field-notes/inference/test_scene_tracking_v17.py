import copy
import subprocess
import cv2 as cv
import numpy as np
import pytest
from studio_mv_scene_render import tracked_projection,render_recipe


def test_tracked_recipe_translation_and_cut(tmp_path):
    cv.setNumThreads(2)
    rng=np.random.default_rng(17);base=rng.integers(0,255,(120,160,3),dtype=np.uint8)
    source=tmp_path/'moving.mp4';cut=tmp_path/'cut.mp4';art=tmp_path/'art.png';output=tmp_path/'output.mp4'
    for path,with_cut in ((source,False),(cut,True)):
        frames=[]
        for i in range(12):
            f=cv.warpAffine(base,np.float32([[1,0,i],[0,1,0]]),(160,120),borderMode=cv.BORDER_REFLECT_101)
            if with_cut and i>=6:f=np.zeros_like(f)
            frames.append(f.tobytes())
        subprocess.run(['ffmpeg','-v','error','-y','-f','rawvideo','-pixel_format','bgr24','-video_size','160x120','-framerate','24','-i','pipe:0','-c:v','libx264','-pix_fmt','yuv420p',str(path)],input=b''.join(frames),check=True,timeout=30)
    assert cv.imwrite(str(art),np.full((24,24,4),255,np.uint8))
    cfg={'mode':'projection','asset':str(art),'quad':[[40,40],[70,40],[70,70],[40,70]],'track_region':[.15,.15,.65,.65]}
    positions,stats=tracked_projection(source,0,12,24,160,120,{**cfg,'depth_anchor':[.4,.4]},lambda:None)
    assert np.max(np.abs(positions[-1][0]-np.asarray(cfg['quad'])-[11,0]))<1.5
    assert abs(positions[-1][1][0]-(.4+11/160))<.01
    assert stats['min_track_confidence']>=.65
    with pytest.raises(ValueError,match='inside tracked region'):tracked_projection(source,0,12,24,160,120,{**cfg,'depth_anchor':[.99,.99]},lambda:None)
    recipe={'fps':24,'frames':12,'size':[160,120],'sources':{'p':str(source)},'performance':[0,12,'p',0],'layers':{'p':cfg}}
    report=render_recipe(recipe,output);assert report['frames']==12 and report['shots'][0]['min_track_confidence']>=.65
    before=output.read_bytes();bad=copy.deepcopy(recipe);bad['sources']['p']=str(cut)
    with pytest.raises(ValueError,match='Track lost'):render_recipe(bad,output)
    assert output.read_bytes()==before


def test_projected_appearance():
    from studio_mv_scene import place_layer
    bg=np.full((100,160,3),30,np.uint8);bg[:,80:]=180
    art=np.full((30,30,4),255,np.uint8);q=[[25,25],[135,25],[135,75],[25,75]]
    raw=place_layer(bg,art,q);lit=place_layer(bg,art,q,light=1)
    assert lit[50,45,0]<lit[50,115,0] and lit[50,115,0]<=raw[50,115,0]
    assert np.array_equal(place_layer(bg,art,q,light=1,opacity=0),bg)
    with pytest.raises(ValueError):place_layer(bg,art,q,light=2)
