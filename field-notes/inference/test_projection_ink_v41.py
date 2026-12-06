import cv2 as cv
import numpy as np
import pytest
from studio_mv_projection_ink import projected_ink


def legacy(asset,quad,size):
    w,h=size;ah,aw=asset.shape[:2]
    white=np.zeros_like(asset);white[:,:,:3]=255;white[:,:,3]=asset[:,:,3]
    rgba=white.astype(np.float32)/255;rgba[:,:,:3]*=rgba[:,:,3:4]
    m=cv.getPerspectiveTransform(np.float32([[0,0],[aw-1,0],[aw-1,ah-1],[0,ah-1]]),np.float32(quad))
    layer=cv.warpPerspective(rgba,m,(w,h))*1.;a=layer[:,:,3:4]
    base=np.zeros((h,w,3),np.uint8).astype(np.float32)/255;out=base.copy();out=layer[:,:,:3]+out*(1-a)
    return np.rint(np.clip(out,0,1)*255).astype(np.uint8)[:,:,0].astype(np.float32)/255


@pytest.mark.parametrize('quad',[[[20,10],[260,30],[245,160],[5,150]],[[-50,5],[300,0],[300,170],[-40,180]],[[150,50],[180,60],[177,95],[141,89]]])
def test_legacy_ink_matches(quad):
    asset=np.random.default_rng(41).integers(0,256,(71,91,4),dtype=np.uint8)
    a=legacy(asset,quad,(320,180));b=projected_ink(asset,quad,(320,180));np.testing.assert_array_equal(a,b)
    occ=np.random.default_rng(1).random(a.shape,dtype=np.float32)
    assert float(np.sum(a*(1-occ))/a.sum())==float(np.sum(b*(1-occ))/b.sum())


def test_invalid_quad_and_asset():
    a=np.zeros((20,20,4),np.uint8);q=[[1,1],[20,1],[20,20],[1,20]]
    with pytest.raises(ValueError):projected_ink(a[:,:,:3],q,(320,180))
    with pytest.raises(ValueError):projected_ink(a,[[0,0]]*4,(320,180))
    with pytest.raises(ValueError):projected_ink(a,q,(1,180))


def test_compatible_fallback_preserves_legacy_pixels(monkeypatch):
    import studio_mv_projection_ink as p
    monkeypatch.setattr(p,'_single_channel_compatible',lambda:False)
    rng=np.random.default_rng(51)
    for w,h in ((320,180),(640,360),(1920,1080)):
        asset=rng.integers(0,256,(71,91,4),dtype=np.uint8)
        q=np.float32([[.1*w,.1*h],[.9*w,.05*h],[.8*w,.9*h],[.05*w,.85*h]])
        np.testing.assert_array_equal(p.projected_ink(asset,q,(w,h)),legacy(asset,q,(w,h)))
