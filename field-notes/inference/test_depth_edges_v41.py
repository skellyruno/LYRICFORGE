import cv2 as cv
import numpy as np
import pytest
from studio_mv_depth_edges import upsample_depth


def scene():
    y,x=np.mgrid[:180,:320];truth=np.where(x>133+.36*y,.82,.18).astype(np.float32)
    rgb=np.repeat(np.where(truth>.5,190,55).astype(np.uint8)[...,None],3,2)
    d=cv.resize(truth,(40,23),interpolation=cv.INTER_AREA)
    return truth,rgb,d


def test_known_slanted_edge():
    truth,f,d=scene();b=cv.resize(d,(320,180));a,r=upsample_depth(d,f,return_report=True)
    assert np.mean(abs(a-truth))<np.mean(abs(b-truth))
    assert r['refined_fraction']>0 and r['max_adjustment']<=.096001


def test_flat_depth_unchanged():
    f=np.random.default_rng(4).integers(0,255,(90,160,3),dtype=np.uint8);d=np.full((23,40),.4,np.float32)
    np.testing.assert_array_equal(upsample_depth(d,f),cv.resize(d,(160,90)))


def test_black_frame_does_not_sharpen():
    _,f,d=scene();f[:]=9
    np.testing.assert_array_equal(upsample_depth(d,f),cv.resize(d,(320,180)))


def test_no_image_edge_does_not_sharpen():
    _,f,d=scene();f[:]=100
    np.testing.assert_array_equal(upsample_depth(d,f),cv.resize(d,(320,180)))


def test_strength_zero_and_native():
    _,f,d=scene();b=cv.resize(d,(320,180));np.testing.assert_array_equal(upsample_depth(d,f,strength=0),b);np.testing.assert_array_equal(upsample_depth(b,f),b)


@pytest.mark.parametrize('bad',[np.full((4,4),np.nan),np.full((4,4),2.),np.zeros((181,321)),np.zeros((2,2,3))])
def test_invalid_depth(bad):
    _,f,_=scene()
    with pytest.raises(ValueError):upsample_depth(bad,f)


def test_temporal_depth_opt_in_preserves_internal_grid():
    from studio_scene_depth import TemporalDepth
    class Fake:
        def infer(self,frame):return cv.cvtColor(frame,cv.COLOR_BGR2GRAY).astype(np.float32)
    truth,f,d=scene();legacy=TemporalDepth(Fake(),max_side=64);guided=TemporalDepth(Fake(),max_side=64,refine_edges=True)
    a,info=legacy.update(f);b,metrics=guided.update(f)
    assert a.shape==b.shape==f.shape[:2];np.testing.assert_array_equal(legacy.previous,guided.previous)
    assert 'edge_refinement' not in info and metrics['edge_refinement']['refined_fraction']>0
    assert np.max(abs(b-a))<=.096001
    with pytest.raises(ValueError):TemporalDepth(Fake(),refine_edges=1)
