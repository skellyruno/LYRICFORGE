import numpy as np
from pathlib import Path
import pytest,cv2
from studio_performer import Performer,TemporalMatte,track
from studio_performer_models import MODELS,verify

def test_pinned_pack():
    root=Path('performer-models')
    if not root.is_dir():pytest.skip('Optional pinned performer pack not installed')
    for key in MODELS:assert verify(root,key).is_file()

@pytest.mark.parametrize('kind,keys',[('pose',('person','pose')),('hand',('palm','hand')),('mask',('mask',))])
def test_real_model_inference(kind,keys):
    root=Path('performer-models')
    for key in keys:
        if not (root/MODELS[key]['name']).is_file():pytest.skip('Optional model unavailable: '+key)
        verify(root,key)
    model=Performer(root,body=kind=='pose',hands=kind=='hand',mask=kind=='mask')
    blank=np.zeros((180,320,3),np.uint8)
    if kind!='mask':assert model.detect(blank,kind)==[]
    else:
        p=model.probability(blank);assert p.shape==(180,320) and np.isfinite(p).all() and p.max()<=1
        matte,coverage=TemporalMatte(model).update(blank)
        assert matte.shape==p.shape and coverage<.02

def test_temporal_matte_and_association(tmp_path):
    from studio_performer import choose,overlap
    class Fake:
        cv=cv2
        def probability(self,frame):
            return (frame[:,:,0]>100).astype(np.float32)
    matte=TemporalMatte(Fake())
    f=np.zeros((180,320,3),np.uint8);f[45:135,100:200]=255
    p,c=matte.update(f);assert p[90,150]>.95 and p[10,10]<.05 and c>.1
    f2=np.roll(f,5,axis=1);p,c=matte.update(f2);assert p[90,204]>.9 and p[90,90]<.1
    assert choose([dict(region=[.2,.2,.4,.4]),dict(region=[.22,.2,.4,.4])],[.21,.2,.4,.4]) is None
    assert overlap([.2,.2,.4,.4],[.2,.2,.4,.4])==pytest.approx(1)

def test_pose_transform_geometry(tmp_path):
    # Controlled landmark fixtures test the association and normalized clock,
    # not model accuracy. The pinned pack test independently runs actual DNN.
    class Fake:
        def __init__(self):self.i=0
        def detect(self,frame,kind):
            dx=self.i*2;self.i+=1
            points=np.zeros((33,3),np.float32);valid=np.zeros(33,bool)
            for j,x,y in [(11,120,65),(12,180,65),(23,130,115),(24,170,115),(0,150,40),(13,110,90)]:
                points[j]=[x+dx,y,0];valid[j]=True
            return [dict(region=[(100+dx)/320,.2,.3,.5],points=points,valid=valid,anchors=(11,12,23,24),confidence=.95)]
    p=tmp_path/'pose.avi';w=cv2.VideoWriter(str(p),cv2.VideoWriter_fourcc(*'MJPG'),30,(320,180));assert w.isOpened()
    for _ in range(15):w.write(np.zeros((180,320,3),np.uint8))
    w.release();r=track(p,0,.5,[.31,.2,.3,.5],mode='pose',model=Fake())
    assert len(r['frames'])==15 and r['hidden_frames']==0
    assert r['frames'][-1]['matrix'][0][2]*320==pytest.approx(28,abs=.1)
    assert len(r['frames'][-1]['landmarks'])==33

def test_crop_propagation():
    from studio_performer_continuity import propagate
    rng=np.random.default_rng(20);a=rng.integers(0,255,(180,320,3),dtype=np.uint8);a=cv2.GaussianBlur(a,(5,5),.8)
    b=cv2.warpAffine(a,np.float32([[1,0,4],[0,1,2]]),(320,180));row={'region':[.2,.2,.6,.6],'crop':np.array([70.,40.,230.,140.,150.,100.,150.,40.,150.,55.,150.,20.,.9])}
    q=propagate(a,b,row);assert q is not None;assert np.max(np.abs(q[:-1]-row['crop'][:-1]-np.tile([4,2],6)))<1
    assert propagate(a,np.zeros_like(a),row) is None

def test_matte_cut():
    class Fake:
        cv=cv2
        def probability(self,frame):return (frame[:,:,0]>100).astype(np.float32)*.6
    t=TemporalMatte(Fake());a=np.full((180,320,3),240,np.uint8);b=np.zeros_like(a)
    t.update(a);m,c=t.update(b);assert not m.any() and c==0

def test_selected_subject_matte():
    from studio_performer_continuity import encode_subject_mask,subject_matte
    from studio_tracked_graphic import config
    p=np.zeros((33,3),np.float32);v=np.zeros(33,bool)
    for i,x,y in [(11,70,45),(12,110,45),(23,75,100),(24,105,100)]:
        p[i]=[x,y,0];v[i]=True
    mask=np.zeros((180,320),np.uint8);mask[20:170,45:135]=255
    encoded=encode_subject_mask(mask,p,v);assert encoded
    result=subject_matte(encoded,1920,1080)
    assert result.shape==(1080,1920) and result[450,540]>.99 and result[450,1200]<.01
    assert encode_subject_mask(np.roll(mask,160,axis=1),p,v) is None
    assert subject_matte(None,320,180) is None
    with pytest.raises(ValueError,match='body anchor'):
        config(dict(region=[.2,.2,.3,.4],style='subject',mode='similarity',aspect='landscape',text=''))
