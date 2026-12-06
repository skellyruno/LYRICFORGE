import numpy as np
import pytest
from studio_mv_object_locator import PartLocator, locate_shot, iou

class FixtureLocator(PartLocator):
    def __init__(self):
        self.name='prop'; self.policy=None
    def candidates(self,image):
        k=int(image[0,0,0]);box=(12,12,48,60)
        if k==1:return [{'box':box,'score':.8}]
        if k==2:return [{'box':(0,0,32,32),'score':.3}]
        if k==3:return [{'box':box,'score':.8},{'box':(48,12,78,60),'score':.79}]
        if k==4:return [{'box':(48,12,78,60),'score':.8}]
        return []

def frame(k):
    a=np.zeros((80,80,3),np.uint8);a[0,0,0]=k;return a

def test_locator_calibration_and_ambiguity():
    loc=FixtureLocator();truth=(12,12,48,60)
    assert loc.query(frame(1)) is None
    policy=loc.calibrate([(frame(1),truth)]*3,[frame(2)]*3)
    assert policy['positive_floor']==.8 and policy['negative_ceiling']==.3
    assert loc.query(frame(1))['box']==truth
    assert loc.query(frame(2)) is None and loc.query(frame(3)) is None
    with pytest.raises(ValueError,match='not separable'):loc.calibrate([(frame(1),truth)]*3,[frame(1)]*3)
    assert loc.query(frame(1)) is None

def test_locator_shot_rejection_and_cancel():
    loc=FixtureLocator();loc.calibrate([(frame(1),(12,12,48,60))]*3,[frame(2)]*3)
    box,rows=locate_shot([frame(1)]*6,loc)
    assert box==(4,4,56,68) and len(rows)==6
    assert iou(rows[0]['box'],rows[-1]['box'])==1
    with pytest.raises(ValueError,match='rejected'):locate_shot([frame(1),frame(2)],loc)
    with pytest.raises(ValueError,match='continuity'):locate_shot([frame(1),frame(4)],loc)
    with pytest.raises(ValueError,match='cut'):locate_shot([frame(1),np.full((80,80,3),255,np.uint8)],loc)
    def cancel():raise RuntimeError('Cancelled')
    with pytest.raises(RuntimeError,match='Cancelled'):locate_shot([frame(1)]*6,loc,cancel=cancel)

def test_localized_atlas_preserves_output_on_rejection(tmp_path):
    from studio_mv_isolation_atlas import export_localized_atlas
    class Memory:policy={'prop':{}}
    loc=FixtureLocator();loc.calibrate([(frame(1),(12,12,48,60))]*3,[frame(2)]*3)
    path=tmp_path/'atlas.png';path.write_bytes(b'previous')
    with pytest.raises(ValueError,match='rejected'):export_localized_atlas([frame(1)]*5+[frame(2)],loc,None,memory=Memory(),object_name='prop',output=path)
    assert path.read_bytes()==b'previous'
