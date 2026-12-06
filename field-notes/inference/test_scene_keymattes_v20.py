import cv2 as cv
import numpy as np
import pytest
from studio_mv_keymattes import interpolate_mattes


def fixture():
    cv.setNumThreads(2);rng=np.random.default_rng(72)
    f=rng.integers(15,60,(100,160,3),dtype=np.uint8);f[25:75,50:100]=rng.integers(100,240,(50,50,3),dtype=np.uint8)
    m=np.zeros(f.shape[:2],np.float32);m[25:75,50:100]=1
    frames=[cv.warpAffine(f,np.float32([[1,0,i],[0,1,0]]),(160,100),borderMode=cv.BORDER_REFLECT_101) for i in range(9)]
    masks=[np.roll(m,i,axis=1) for i in range(9)]
    return frames,masks


def test_interpolation_ground_truth():
    frames,masks=fixture();out,rows=interpolate_mattes(frames,{0:masks[0],8:masks[8]})
    assert len(out)==len(rows)==9 and min(r['agreement'] for r in rows)>.9
    for a,b in zip(out,masks):
        a=a>.5;b=b>.5
        assert np.count_nonzero(a&b)/np.count_nonzero(a|b)>.96


def test_rejection():
    frames,masks=fixture()
    with pytest.raises(ValueError,match='bracket'):interpolate_mattes(frames,{0:masks[0]})
    with pytest.raises(ValueError,match='disagree'):interpolate_mattes(frames,{0:masks[0],8:np.roll(masks[8],30,axis=1)})
    frames[4]=255-frames[4]
    with pytest.raises(ValueError,match='cut'):interpolate_mattes(frames,{0:masks[0],8:masks[8]})


def test_shared_keyframe_report():
    frames,masks=fixture();out,rows=interpolate_mattes(frames,{0:masks[0],4:masks[4],8:masks[8]})
    assert len(out)==len(rows)==9 and [r['frame'] for r in rows]==list(range(9))
    assert [r['frame'] for r in rows if r['anchor']]==[0,4,8]
    assert np.array_equal(out[4]>.5,masks[4]>.5)
