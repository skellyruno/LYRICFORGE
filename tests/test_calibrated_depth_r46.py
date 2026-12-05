import cv2 as cv
import numpy as np
import pytest
import studio_calibrated_depth as s
K=np.array([[480.,0,320.],[0,480.,180.],[0,0,1.]])


def images():
    # Actual textured foreground and background image planes with different parallax.
    rng=np.random.default_rng(47);bg=rng.integers(0,256,(360,640,3),dtype=np.uint8);bg=cv.GaussianBlur(bg,(5,5),.75)
    fg=rng.integers(0,256,(120,170,3),dtype=np.uint8);fg=cv.GaussianBlur(fg,(3,3),.5)
    a=bg.copy();a[120:240,220:390]=fg
    b=np.roll(bg,-24,axis=1);b[120:240,172:342]=fg
    return a,b


def test_real_surface_depth_and_occlusion():
    a,b=images();r=s.reconstruct(a,b,K,np.eye(3),[-.2,0,0],near=1.5,far=6.)
    z=r['points'][:,:,2];bg=z[20:100,180:500];fg=z[132:228,235:370]
    assert r['coverage']>.50 and np.isfinite(bg).mean()>.85 and np.isfinite(fg).mean()>.85
    assert np.nanmedian(np.abs(bg-4))<.05 and np.nanmedian(np.abs(fg-2))<.05
    assert np.isnan(z[130:230,197:219]).mean()>.50
    print('depth coverage',r['coverage'],'bg/fg',np.nanmedian(bg),np.nanmedian(fg))
    reverse=s.reconstruct(b,a,K,np.eye(3),[.2,0,0],near=1.5,far=6.)
    assert reverse['coverage']>.50 and abs(np.nanmedian(reverse['points'][132:228,185:328,2])-2)<.05


def test_abstains_on_flat_scene():
    a=np.zeros((360,640,3),np.uint8)
    with pytest.raises(ValueError,match='Insufficient'):s.reconstruct(a,a,K,np.eye(3),[-.2,0,0],near=1.5,far=6.)
    with pytest.raises(ValueError,match='Vertical'):s.reconstruct(a,a,K,np.eye(3),[0,-.2,0],near=1.5,far=6.)
