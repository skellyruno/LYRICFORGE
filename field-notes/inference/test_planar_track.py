import cv2,numpy as np,pytest
from studio_planar_track import track

def video(tmp_path,cut=False):
    rng=np.random.default_rng(21);img=rng.integers(0,255,(240,320),dtype=np.uint8);img=cv2.GaussianBlur(img,(3,3),.8);p=tmp_path/'source.avi';w=cv2.VideoWriter(str(p),cv2.VideoWriter_fourcc(*'MJPG'),30,(320,240))
    for i in range(60):
        m=np.float32([[1,0,.6*i],[0,1,.25*i]]);frame=cv2.warpAffine(img,m,(320,240));frame=frame if not cut or i<25 else np.zeros_like(frame);w.write(cv2.cvtColor(frame,cv2.COLOR_GRAY2BGR))
    w.release();return p

def test_translation(tmp_path):
    r=track(video(tmp_path),0,2,(.15,.15,.60,.60));m=r['frames'][-1]['matrix'];assert abs(m[0][2]*320-35.4)<1.5;assert abs(m[1][2]*240-14.75)<1.5;assert min(x['confidence'] for x in r['frames'])>.9

def test_cut_rejected(tmp_path):
    with pytest.raises(ValueError,match='[Tt]rack|confidence'):track(video(tmp_path,True),0,2,(.15,.15,.6,.6))

def test_invalid(tmp_path):
    with pytest.raises(ValueError):track(tmp_path/'bad',0,2,(.8,.1,.5,.5))
