import cv2 as cv
import numpy as np
import pytest
from studio_mv_subject_gate import select_component


def example():
    p=np.zeros((33,3),np.float32);v=np.zeros(33,bool)
    for i,xy in zip((11,12,23,24),((65,45),(115,45),(70,120),(110,120))):p[i,:2]=xy;v[i]=True
    m=np.zeros((180,320),np.uint8);m[20:165,45:135]=255
    return m,p,v


def test_clean_exact():
    m,p,v=example();np.testing.assert_array_equal(select_component(m,p,v),m)


def test_remove_detached_person():
    m,p,v=example();dirty=m.copy();dirty[30:160,180:260]=255
    np.testing.assert_array_equal(select_component(dirty,p,v),m)


def test_reject_unsupported():
    m,p,v=example();assert select_component(np.roll(m,150,1),p,v) is None
    v[11]=v[12]=False;assert select_component(m,p,v) is None


def test_refuse_small_component_in_broad_mask():
    m,p,v=example();m[:]=0;m[68:100,78:104]=255;m[0:180,150:320]=255
    assert select_component(m,p,v) is None


def test_two_competing_seed_components():
    m,p,v=example();m[:,88:92]=0
    assert select_component(m,p,v) is None


def test_invalid_input():
    m,p,v=example();p[11,0]=np.nan
    assert select_component(m,p,v) is None
    assert select_component(None,p,v) is None


def test_independent_corroboration():
    from studio_mv_subject_gate import corroborate
    m,p,v=example();a=m.astype(np.float32)/255
    assert corroborate(a,a)==1
    with pytest.raises(ValueError,match='independent person support'):corroborate(a,np.full_like(a,.12))
    with pytest.raises(ValueError):corroborate(a,np.full_like(a,np.nan))
    with pytest.raises(ValueError):corroborate(a,np.zeros((8,8)))
