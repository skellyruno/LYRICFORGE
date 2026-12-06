import cv2 as cv
import numpy as np
import pytest
from studio_mv_editorial import affine_roi,GhostHistory,collage,refine_subject

cv.setNumThreads(1)

@pytest.mark.parametrize('angle,scale,x,y',[(0,1,0,0),(32,.8,70,90),(135,1.4,200,-20),(-35,.42,-40,150),(0,1,900,700)])
def test_roi_warp(angle,scale,x,y):
    f=np.random.default_rng(2).random((70,95,4),dtype=np.float32);m=cv.getRotationMatrix2D((47.5,35),angle,scale);m[:,2]+=(x,y);size=(320,240)
    ref=cv.warpAffine(f,m,size,flags=cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
    sl,q=affine_roi(f,m,size);out=np.zeros_like(ref)
    if sl is not None:out[sl]=q
    # OpenCV fixed-point coordinate rounding may vary by one interpolation bin.
    assert np.mean(np.abs(ref-out))<.0001
    assert np.percentile(np.abs(ref-out),99.9)<.04


def fixture():
    f=np.full((180,320,3),32,np.uint8);m=np.zeros(f.shape[:2],np.float32);m[35:145,70:125]=1;f[m>0]=180;return f,m


def test_ghost_delay_and_protection():
    f,m=fixture();g=GhostHistory(2,.25,.5)
    for i in range(2):np.testing.assert_array_equal(g.render(f,m),f)
    out=g.render(f,m);assert np.max(out[:,150:205])>32
    np.testing.assert_array_equal(out[m==1],f[m==1]);np.testing.assert_array_equal(out[:,:65],f[:,:65])
    assert len(g.history)==3


def test_cut_clears_donor():
    f,m=fixture();g=GhostHistory(1,.25,.5);g.render(f,m);g.render(f,m)
    new=255-f;np.testing.assert_array_equal(g.render(new,m),new);assert len(g.history)==1


def test_invalid_subject():
    f,m=fixture();g=GhostHistory()
    with pytest.raises(ValueError):g.render(f,m*0)
    with pytest.raises(ValueError):GhostHistory(delay=17)
    with pytest.raises(ValueError):g.render(f,np.full(m.shape,np.nan))


def test_collage_endpoints_and_aspect():
    f,m=fixture();donor=255-f
    for t in (0,1):np.testing.assert_array_equal(collage(f,donor,t),f)
    out=collage(f,donor,.5);assert out.shape==f.shape and out.dtype==f.dtype;assert np.any(out!=f)


def test_refine_subject_cores():
    f,m=fixture();rgb,a=refine_subject(f,m)
    assert a.shape==m.shape;assert np.all((a>=0)&(a<=1));assert a[70,90]==1 and a[0,0]==0
    np.testing.assert_array_equal(rgb[70,90],f[70,90]);np.testing.assert_array_equal(rgb[0,0],f[0,0])


def test_ambiguous_and_broad_masks_rejected():
    f,m=fixture();m[35:145,200:255]=1
    with pytest.raises(ValueError,match='Ambiguous'):GhostHistory().render(f,m)
    with pytest.raises(ValueError,match='Invalid ghost subject'):GhostHistory().render(f,np.ones_like(m))
