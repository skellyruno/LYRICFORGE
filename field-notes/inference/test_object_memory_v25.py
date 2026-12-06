import os
import numpy as np
import pytest
from studio_mv_object_memory import tensor,CalibratedObjectMemory,ObjectEncoder


class Controlled:
    def embed(self,x):return np.asarray(x,dtype=np.float32)


def test_calibrated_object_gates():
    m=CalibratedObjectMemory(Controlled());m.enroll('fictional-prop',[[1,0,0],[.98,.20,0]])
    assert m.query([1,.1,0]) is None
    p=[[.95,.1,.25],[.94,-.1,.25],[.90,.2,.35]];n=[[0,1,0],[0,0,1],[-1,.1,0]]
    assert m.calibrate('fictional-prop',p,n)['positive_floor']>.9
    assert m.query([.9,.1,.2])['object']=='fictional-prop' and m.query([0,1,0]) is None
    with pytest.raises(ValueError,match='not separable'):m.calibrate('fictional-prop',p,[p[0],p[1],p[2]])
    assert m.query([1,.1,0]) is None
    with pytest.raises(ValueError,match='duplicate'):m.calibrate('fictional-prop',[[1,0,0],p[1],p[2]],n)
    m.calibrate('fictional-prop',p,n);m.enroll('competing-prop',[[.99,.01,.01],[.97,.21,.01]])
    assert m.query([1,.1,0]) is None
    m.calibrate('fictional-prop',p,n);assert m.query([1,.1,0]) is None


def test_object_tensor_alpha_and_bounds():
    a=np.zeros((100,80,4),np.uint8);a[15:85,20:60]=[25,40,200,255];a[:,:,:3]=[25,40,200]
    b=a.copy();b[b[:,:,3]==0,:3]=255
    assert np.array_equal(tensor(a),tensor(b));assert tensor(a).shape==(1,3,224,224)
    with pytest.raises(ValueError,match='Empty'):tensor(np.zeros_like(a))


@pytest.mark.skipif(not os.environ.get('SKELLYMOTION_OBJECT_MODELS'),reason='optional pinned model not installed')
def test_actual_object_encoder_contract():
    import cv2 as cv
    encoder=ObjectEncoder();a=np.full((180,180,3),127,np.uint8);cv.circle(a,(90,75),46,(15,20,200),-1);cv.rectangle(a,(65,120),(115,170),(20,220,30),-1)
    b=np.full_like(a,127);cv.rectangle(b,(20,20),(160,160),(200,35,20),-1);cv.line(b,(20,20),(160,160),(255,255,255),10)
    x,y,z=encoder.embed(a),encoder.embed(a),encoder.embed(b)
    assert x.shape==(384,) and np.isfinite(x).all() and abs(np.linalg.norm(x)-1)<1e-5
    assert float(x@y)>.9999 and float(x@z)<.99
