"""Controlled tests of the actual optional TemporalDepth scale-lock dispatch."""
import numpy as np
import pytest
from studio_scene_depth import TemporalDepth

class Fake:
    def infer(self, frame):
        h,w=frame.shape[:2];y,x=np.mgrid[0:h,0:w]
        return (.15+.5*x/(w-1)+.2*y/(h-1)).astype(np.float32)

def test_scale_lock_on_static_textured_picture():
    rng=np.random.default_rng(39);f=rng.integers(30,220,(180,320,3),dtype=np.uint8)
    d=TemporalDepth(Fake(),lock_scale=True)
    a,info=d.update(f)
    b,info=d.update(f)
    assert 'scale_lock' in info and info['scale_lock']['inlier_fraction']>.95
    assert np.mean(np.abs(a-b))<.005
    assert not info['cut']

def test_scale_lock_refuses_textureless_picture():
    f=np.full((180,320,3),80,np.uint8)
    d=TemporalDepth(Fake(),lock_scale=True);d.update(f)
    with pytest.raises(ValueError,match='relative-depth scale evidence'):d.update(f)
    assert d.previous is None

def test_legacy_flat_picture_unchanged():
    f=np.full((180,320,3),80,np.uint8);d=TemporalDepth(Fake())
    a,_=d.update(f);b,info=d.update(f)
    np.testing.assert_array_equal(a,b)
    assert 'scale_lock' not in info
