import numpy as np
import pytest
from studio_mv_exposure_memory import ExposurePartCropMemory,_LUT


def image(k):return np.full((64,64,3),k,np.uint8)

class Fixture(ExposurePartCropMemory):
    def __init__(self):
        self.name='puppet';self.policy={};self.calls=[];self.bad=False
    def evidence(self,crop):
        k=int(crop[0,0,0]);self.calls.append(k)
        if k in (20,int(_LUT[20])):return dict(score=.8,crop_score=.6,parts=[.1,.2])
        if k==int(_LUT[10]):return dict(score=.81,crop_score=.6,parts=[.1,.2])
        if k==10:return dict(score=.7,crop_score=.6,parts=[.01,.2])
        if k==int(_LUT[2]) and self.bad:return dict(score=.79,crop_score=.6,parts=[.1,.2])
        return dict(score=.2,crop_score=.4,parts=[-.1,.2])


def test_exposure_calibration_and_retry():
    m=Fixture();assert m.query(image(10)) is None
    p=m.calibrate('puppet',[image(20)]*3,[image(2)]*3)
    assert p['threshold']>=p['raw_threshold'] and p['positive_floor']-p['negative_ceiling']>=.06
    m.calls.clear();assert m.query(image(20))['exposure_view']=='raw' and m.calls==[20]
    assert m.query(image(10))['exposure_view']=='gamma'
    assert m.query(image(2)) is None
    m.calls.clear();assert m.query(image(100)) is None and m.calls==[100]
    assert m.query_matte(image(10),np.ones((64,64),np.float32),(0,0,64,64))['exposure_view']=='gamma'
    assert m.query_matte(image(10),np.ones((64,64),np.float32),(0,0,20,20)) is None
    # A transformed hard-negative collision invalidates the whole new policy.
    m.bad=True
    with pytest.raises(ValueError,match='not separable'):m.calibrate('puppet',[image(20)]*3,[image(2)]*3)
    assert m.query(image(10)) is None


def test_exposure_raw_gate_not_weakened():
    m=Fixture()
    with pytest.raises(ValueError,match='part evidence'):m.calibrate('puppet',[image(10)]*3,[image(2)]*3)
    assert m.query(image(10)) is None
