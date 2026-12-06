import cv2 as cv
import numpy as np
import pytest
import studio_multiview_scene as s
K=np.array([[720.,0,480.],[0,720.,270.],[0,0,1.]])


def fixture():
    rng=np.random.default_rng(46);x=rng.uniform([-1.8,-1.,4.],[1.5,1.,8.],(300,3));cameras=[];tracks=[]
    for i in range(5):
        r=cv.Rodrigues(np.array([.002*i,.009*i,-.003*i]))[0];t=np.array([.16*i,.006*i,0.]);cameras.append((r,t));p=(x@r.T+t)@K.T;tracks.append(p[:,:2]/p[:,2:])
    a=np.asarray(tracks);a+=rng.normal(0,.12,a.shape);a[2,::7]=np.nan;a[1,:35]=rng.uniform([40,40],[920,500],(35,2));a[3,::6]=rng.uniform([40,40],[920,500],(50,2))
    return x,a,cameras


def test_common_scale_and_intermediate_outliers():
    x,a,cams=fixture();r=s.solve_tracks(a,K,960,540)
    assert len(r['points'])>220 and r['median_reprojection_px']<.5 and r['p95_reprojection_px']<1.5
    assert len(r['cameras'])==5 and min(r['observations'])>=3
    for found,(rot,t) in zip(r['cameras'],cams):
        assert np.linalg.norm(np.asarray(found['rotation'])-rot)<.025
        assert np.linalg.norm(np.asarray(found['translation'])-t/.64)<.07
    anchor=np.array([[0,0,5],[.4,0,5],[-.4,.2,5]])/.64
    for found,(rot,t) in zip(r['cameras'],cams):
        projected=s.project_points(anchor,found,K);truth=s.project_points(anchor,{'rotation':rot,'translation':t/.64},K)
        assert np.max(np.linalg.norm(projected-truth,axis=1))<14
    print('multiview',len(r['points']),r['median_reprojection_px'],r['p95_reprojection_px'])


def test_bad_middle_view_rejected():
    _,a,_=fixture();a[2]=np.nan
    with pytest.raises(ValueError,match='Intermediate|intermediate'):s.solve_tracks(a,K,960,540)
    _,a,_=fixture();a[2]=np.random.default_rng(2).uniform([40,40],[920,500],a[2].shape)
    with pytest.raises(ValueError):s.solve_tracks(a,K,960,540)
    with pytest.raises(ValueError,match='texture'):s.reconstruct([np.zeros((540,960,3),np.uint8)]*3,K)


def image_fixture():
    rng=np.random.default_rng(460);frames=[np.full((540,960,3),22,np.uint8) for _ in range(4)];locations=[]
    for y in range(65,490,72):
        for x in range(65,775,72):
            z=rng.uniform(4,8);p=np.array([(x-480)*z/720,(y-270)*z/720,z]);centers=[]
            for i in range(4):
                q=p+np.array([.18*i,0,0]);h=K@q;u,v=np.round(h[:2]/h[2]).astype(int);centers.append((u,v))
            if any(not 18<u<942 or not 18<v<522 or frame[v-17:v+18,u-17:u+18].max()>22 for frame,(u,v) in zip(frames,centers)):continue
            patch=cv.resize(rng.integers(35,255,(11,11),dtype=np.uint8),(33,33),interpolation=cv.INTER_NEAREST);patch=np.repeat(patch[:,:,None],3,axis=2)
            for frame,(u,v) in zip(frames,centers):frame[v-16:v+17,u-16:u+17]=patch
            locations.append(p)
    assert len(locations)>35
    return frames


def test_real_image_multiview_matching():
    result=s.reconstruct(image_fixture(),K)
    assert len(result['points'])>100 and len(result['cameras'])==4 and result['p95_reprojection_px']<2
    print('image-feature evidence',len(result['points']),result['median_reprojection_px'],result['p95_reprojection_px'])
