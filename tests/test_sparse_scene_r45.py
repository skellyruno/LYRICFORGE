import numpy as np
import cv2 as cv
import pytest
import studio_sparse_scene as s

K=np.array([[720.,0,480.],[0,720.,270.],[0,0,1.]])


def fixture(planar=False,rotation=False):
    rng=np.random.default_rng(45);x=rng.uniform([-2,-1.1,4],[2,1.1,9],(250,3))
    if planar:x[:,2]=6
    r,_=cv.Rodrigues(np.array([.015,.06,-.02]));t=np.array([.55,.03,.04]) if not rotation else np.zeros(3)
    def project(x):
        y=x@K.T;return y[:,:2]/y[:,2:]
    a,b=project(x),project(x@r.T+t);a+=rng.normal(0,.1,a.shape);b+=rng.normal(0,.1,b.shape)
    valid=np.all((a>=0)&(a<[960,540])&(b>=0)&(b<[960,540]),axis=1)
    return a[valid],b[valid],r,t


def test_calibrated_structure_with_outliers():
    a,b,r,t=fixture();rng=np.random.default_rng(55);b[:30]=rng.uniform([50,50],[910,490],(30,2))
    result=s.solve_matches(a,b,K,960,540)
    assert result['triangulated']>180 and result['median_reprojection_px']<.4 and result['median_parallax_degrees']>2
    assert np.linalg.norm(np.array(result['rotation'])-r)<.025
    assert np.dot(result['translation_unit'],t/np.linalg.norm(t))>.98
    assert 'unknown metric scale' in result['scope']


@pytest.mark.parametrize('planar,rotation',[(True,False),(False,True)])
def test_degenerate_views_rejected(planar,rotation):
    a,b,_,_=fixture(planar,rotation)
    with pytest.raises(ValueError):s.solve_matches(a,b,K,960,540)


def test_blank_and_invalid_calibration():
    with pytest.raises(ValueError,match='texture'):s.reconstruct(np.zeros((540,960,3),np.uint8),np.zeros((540,960,3),np.uint8),K)
    a,b,_,_=fixture()
    with pytest.raises(ValueError,match='intrinsics'):s.solve_matches(a,b,np.eye(3),960,540)


def test_image_feature_matching():
    rng=np.random.default_rng(88);a=np.full((540,960,3),20,np.uint8);b=a.copy();r,_=cv.Rodrigues(np.array([0,.015,0]));t=np.array([.4,0,0]);count=0
    for y in range(65,490,70):
        for x in range(65,820,70):
            z=rng.uniform(4,8);p=np.array([(x-480)*z/720,(y-270)*z/720,z]);q=r@p+t;h=K@q;u,v=np.round(h[:2]/h[2]).astype(int)
            if not 18<u<942 or not 18<v<522:continue
            if b[v-17:v+18,u-17:u+18].max()>20:continue
            patch=cv.resize(rng.integers(35,255,(11,11),dtype=np.uint8),(33,33),interpolation=cv.INTER_NEAREST);patch=np.repeat(patch[:,:,None],3,axis=2)
            a[y-16:y+17,x-16:x+17]=patch;b[v-16:v+17,u-16:u+17]=patch;count+=1
    assert count>35
    result=s.reconstruct(a,b,K)
    assert result['triangulated']>100 and result['median_reprojection_px']<1 and result['median_parallax_degrees']>1.5
