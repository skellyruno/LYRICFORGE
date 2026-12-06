import copy
import subprocess
import cv2 as cv
import numpy as np
import pytest
from studio_mv_scene_render import render_recipe


class DepthFixture:
    def infer(self,frame):
        h,w=frame.shape[:2];d=np.full((h,w),.4,np.float32);d[:h//6]=.1
        d[h//3:3*h//4,w//2:5*w//8]=.9
        return d


def test_participant_recipe_atomic(tmp_path):
    cv.setNumThreads(2);h,w=120,160;source=tmp_path/'source.mp4'
    frame=np.full((h,w,3),90,np.uint8)
    subprocess.run(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','160x120','-r','24','-i','pipe:0','-c:v','libx264','-pix_fmt','yuv420p',str(source)],input=frame.tobytes()*6,check=True,timeout=30)
    sprites=[]
    for i in range(6):
        a=np.zeros((64,48,4),np.uint8);a[8:56,8+i:32+i]=(25,30,230,255);p=tmp_path/f'sprite{i}.png';assert cv.imwrite(str(p),a);sprites.append(str(p))
    cfg={'mode':'participant','sprites':sprites,'registration':[4,4,44,60],'motion':[[0,.4,.8,.5],[5,.46,.8,.5]],'depth_anchor':[.25,.8],'light':0}
    recipe={'fps':24,'frames':6,'size':[w,h],'sources':{'p':str(source)},'performance':[0,6,'p',0],'layers':{'p':cfg}}
    output=tmp_path/'preview.mp4';r=render_recipe(recipe,output,depth_factory=DepthFixture)
    assert r['frames']==6 and r['shots'][0]['mode']=='participant' and r['shots'][0]['min_visible']>.18
    cap=cv.VideoCapture(str(output));ok,first=cap.read();cap.release();assert ok and first[:,:,2].max()>150
    before=output.read_bytes()
    bad=copy.deepcopy(recipe);bad['layers']['p']['motion'][-1][1]=.01
    with pytest.raises(ValueError,match='clip'):render_recipe(bad,output,depth_factory=DepthFixture)
    assert output.read_bytes()==before
    bad=copy.deepcopy(recipe);bad['layers']['p']['sprites'].pop()
    with pytest.raises(ValueError,match='Sprite count'):render_recipe(bad,output,depth_factory=DepthFixture)
    assert output.read_bytes()==before
    bad=copy.deepcopy(recipe);del bad['layers']['p']['registration']
    with pytest.raises(ValueError,match='stable registration'):render_recipe(bad,output,depth_factory=DepthFixture)
    assert output.read_bytes()==before
    still=copy.deepcopy(recipe);del still['layers']['p']['sprites'];still['layers']['p']['asset']=sprites[0]
    assert render_recipe(still,output,depth_factory=DepthFixture)['frames']==6
