import cv2 as cv
import numpy as np
import pytest
from studio_mv_temporal_edge import temporal_edges


def test_temporal_edges_reduce_contour_jitter_and_preserve_core():
    rng=np.random.default_rng(23);h,w=96,128
    base=rng.integers(15,80,(h,w,3),dtype=np.uint8);base[24:74,36:90]=rng.integers(160,240,(50,54,3),dtype=np.uint8)
    clean=np.zeros((h,w),np.float32);clean[24:74,36:90]=1;clean=cv.GaussianBlur(clean,(3,3),.6)
    masks=[]
    for off in (0,2,0,-2,0):
        m=np.zeros((h,w),np.float32);m[24:74,36+off:90+off]=1;masks.append(cv.GaussianBlur(m,(3,3),.6))
    result,rows=temporal_edges([base]*5,masks)
    err=lambda xs:sum(np.abs(x-clean).mean() for x in xs)
    assert err(result)<err(masks)*.96
    assert np.array_equal(result[0],masks[0]) and np.array_equal(result[-1],masks[-1])
    for a,b in zip(result,masks):assert np.max(np.abs(a-b))<=.20001
    assert all(np.array_equal(a[32:66,44:82],b[32:66,44:82]) for a,b in zip(result,masks))
    with pytest.raises(ValueError,match='cut'):temporal_edges([base,np.full_like(base,255),base],masks[:3])
