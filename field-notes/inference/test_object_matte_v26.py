import os
from types import SimpleNamespace
import cv2 as cv
import numpy as np
import pytest
from studio_mv_object_matte import PatchObjectMatte,isolate_shot
from studio_mv_object_memory import ObjectEncoder


class ColorSession:
    """Synthetic token fixture only: no learned-model performance claim."""
    def run(self,outputs,inputs):
        im=inputs['pixel_values'][0].transpose(1,2,0);side=im.shape[0];grid=side//14
        rgb=cv.resize(im,(grid,grid),interpolation=cv.INTER_AREA).reshape(-1,3)
        v=np.zeros((1,grid*grid+1,384),np.float32);v[0,0,0]=1
        v[0,1:,:3]=rgb;v[0,1:,3]=1
        return [v]


def encoder():return SimpleNamespace(output='last_hidden_state',session=ColorSession(),input=SimpleNamespace(name='pixel_values'))


def picture(offset=0):
    im=np.full((160,160,3),(170,70,25),np.uint8);m=np.zeros(im.shape[:2],np.uint8)
    cv.rectangle(m,(48+offset,40),(110+offset,122),1,-1);im[m>0]=(25,45,220)
    return im,m


class Memory:
    policy={'puppet':{'threshold':.4}}
    def __init__(self,reject=False):self.reject=reject
    def query(self,im):return None if self.reject else {'object':'puppet','score':.8}


def test_patch_matte_geometry_and_input():
    a,m=picture();p=PatchObjectMatte(encoder(),224)
    with pytest.raises(ValueError,match='Enroll'):p.predict(a)
    stats=p.fit([(a,m)]);assert min(stats.values())>=8
    b,label=picture(5);mask,report,margin=p.predict(b,require_complete=True);pred=mask>.5
    assert np.count_nonzero(pred&(label>0))/np.count_nonzero(pred|(label>0))>.90
    assert mask.shape==margin.shape==label.shape and report['removed_pixels']>=0
    with pytest.raises(ValueError,match='Invalid object enrollment'):p.fit([(a,np.ones_like(m))])
    with pytest.raises(ValueError,match='Enroll'):p.predict(a)


def test_patch_shot_identity_cut_and_continuity():
    cv.setNumThreads(2);a,m=picture();p=PatchObjectMatte(encoder(),224);p.fit([(a,m)])
    frames=[picture(i)[0] for i in range(5)]
    masks,rows=isolate_shot(frames,p,memory=Memory(),object_name='puppet')
    assert len(masks)==len(rows)==5 and min(r['mask_agreement'] for r in rows[1:])>.8
    assert all(r['object_score']==.8 for r in rows)
    with pytest.raises(ValueError,match='recognition rejected'):isolate_shot(frames,p,memory=Memory(True),object_name='puppet')
    with pytest.raises(ValueError,match='Calibrate'):isolate_shot(frames,p,memory=Memory(),object_name='other')
    with pytest.raises(ValueError,match='cut'):isolate_shot([frames[0],255-frames[0]],p,memory=Memory(),object_name='puppet')


def test_real_spatial_model_contract():
    root=os.environ.get('SKELLYMOTION_OBJECT_MODELS')
    if not root:pytest.skip('Optional pinned model not configured')
    p=PatchObjectMatte(ObjectEncoder(root),518);im,m=picture();bank=p.fit([(im,m)])
    assert min(bank.values())>=8
    v,a,valid,_=p._features(im,m);assert v.shape==(37*37,384) and np.allclose(np.linalg.norm(v,axis=1),1.,atol=1e-5)
    assert np.any(a>.85) and np.any(a<.03) and np.all(valid>.99)
    out,report,margin=p.predict(im)
    assert np.isfinite(margin).all() and out.shape==m.shape and .003<=report['area']<=.85
