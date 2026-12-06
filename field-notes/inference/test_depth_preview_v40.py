import cv2 as cv
import numpy as np
import pytest
from studio_scene_depth import RelativeDepth,normalize
from studio_mv_depth_diagnostics import audit

class Input:
    name='image';shape=['n',3,'h','w']
class Session:
    def __init__(self):self.shapes=[]
    def run(self,outputs,inputs):
        tensor=inputs['image'];self.shapes.append(tensor.shape)
        h,w=tensor.shape[-2:];return [np.linspace(0,1,h*w,dtype=np.float32).reshape(1,h,w)]

def model():
    m=RelativeDepth.__new__(RelativeDepth);m.input=Input();m.output='depth';m.session=Session();m._last_tensor=None;m._last_raw=None;m.inference_count=0;m.cache_hits=0;return m

def test_preview_does_not_change_full_path():
    m=model();f=np.full((180,320,3),80,np.uint8);a=m.infer(f);b,info=m.preview_infer(f);c=m.infer(f)
    assert info['preview_only'] and info['input_long_side']==392
    assert [max(x[-2:]) for x in m.session.shapes]==[518,392,518]
    np.testing.assert_array_equal(a,c);assert b.shape==a.shape

def test_dark_preview_keeps_full_resolution_and_cache():
    m=model();f=np.full((180,320,3),12,np.uint8);a=m.infer(f);b,info=m.preview_infer(f)
    assert info['input_long_side']==518 and len(m.session.shapes)==1 and m.cache_hits==1
    np.testing.assert_array_equal(a,b)

@pytest.mark.parametrize('bad',[np.zeros((20,20)),np.zeros((20,20,3),np.float32),np.zeros((2,20,3),np.uint8)])
def test_preview_invalid_input(bad):
    with pytest.raises(ValueError):model().preview_infer(bad)

def test_audit_invalid_window():
    with pytest.raises(ValueError):audit('missing',model(),frames=1)
    with pytest.raises(ValueError):audit('missing',model(),start=float('nan'))

def test_audit_reports_failed_lock_without_claiming_render(tmp_path):
    path=tmp_path/'flat.avi';w=cv.VideoWriter(str(path),cv.VideoWriter_fourcc(*'MJPG'),24,(160,120));assert w.isOpened()
    for i in range(4):w.write(np.full((120,160,3),64,np.uint8))
    w.release();r,_=audit(path,model(),frames=4)
    assert r['counts']==dict(initial=2,locked=0,cut=0,rejected=2)
    assert r['rows'][1]['status']=='rejected' and 'reason' in r['rows'][1]
