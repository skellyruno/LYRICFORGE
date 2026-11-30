import cv2 as cv
import numpy as np
import pytest
from studio_mv_subject import SeededSubject,polygon_matte


def test_seeded_translation_and_cut():
    cv.setNumThreads(2);rng=np.random.default_rng(81);h,w=120,160
    bg=np.full((h,w,3),30,np.uint8);f=bg.copy();f[30:90,50:100]=rng.integers(100,240,(60,50,3),dtype=np.uint8)
    seed=polygon_matte(f,[[50/(w-1),30/(h-1)],[99/(w-1),30/(h-1)],[99/(w-1),89/(h-1)],[50/(w-1),89/(h-1)]])
    tracker=SeededSubject();a,_=tracker.update(f,seed)
    for dx in range(1,9):
        moved=cv.warpAffine(f,np.float32([[1,0,dx],[0,1,0]]),(w,h),borderMode=cv.BORDER_REPLICATE)
        a,info=tracker.update(moved);truth=np.roll(seed,dx,axis=1)>0
        assert np.count_nonzero((a>.5)&truth)/np.count_nonzero((a>.5)|truth)>.94
        assert info['agreement']>.8
    with pytest.raises(ValueError):tracker.update(255-moved)
    with pytest.raises(ValueError,match='already lost'):tracker.update(f)


def test_seed_bounds_and_missing():
    f=np.zeros((80,100,3),np.uint8)
    with pytest.raises(ValueError):polygon_matte(f,[[0,0],[.5,0],[2,1]])
    with pytest.raises(ValueError,match='seed required'):SeededSubject().update(f)
    a=polygon_matte(f,[[0,.2],[.5,.2],[.5,.7],[0,.7]])
    with pytest.raises(ValueError,match='boundary'):SeededSubject().update(f,a)
    assert SeededSubject(require_complete=False).update(f,a)[0].sum()>100
