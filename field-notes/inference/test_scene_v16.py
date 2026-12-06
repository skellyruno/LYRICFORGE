import cv2 as cv
import numpy as np
import pytest
from studio_mv_scene import SelectedMatte,relative_occlusion,place_layer,CharacterMemory,story_plan

def test_selected_history_and_missing():
    rng=np.random.default_rng(4);f=rng.integers(0,255,(120,160,3),dtype=np.uint8);a=np.zeros(f.shape[:2],np.float32);a[20:100,40:110]=1;a=cv.GaussianBlur(a,(7,7),0)
    m=SelectedMatte();one,_=m.update(f,a);b=np.clip(a*.98,0,1);two,info=m.update(f,b)
    assert np.array_equal(one,a);assert info['history_fraction']>0;assert np.max(np.abs(two-b))<.02;assert np.all(two[b==0]==0)
    with pytest.raises(ValueError):m.update(f,None)
    with pytest.raises(ValueError):m.update(f,a)

def test_depth_layer_and_ground():
    d=np.full((120,160),.3,np.float32);d[:,80:]=.85;occ,mid=relative_occlusion(d,(.2,.5));assert .29<mid<.31;assert np.all(occ[:,80:]==1);assert not occ[:,:80].any()
    bg=np.full((120,160,3),100,np.uint8);asset=np.zeros((40,40,4),np.uint8);asset[5:35,5:35]=(20,210,20,255);q=[[40,20],[120,20],[120,90],[40,90]]
    plain=place_layer(bg,asset,q);out=place_layer(bg,asset,q,foreground=occ,shadow=.4,reflection=.2)
    assert np.array_equal(out[:,80:],bg[:,80:]);assert np.any(out[:,:80]!=bg[:,:80]);assert np.any(out[90:,:80]!=plain[90:,:80]);assert np.array_equal(out[0],bg[0])
    with pytest.raises(ValueError):relative_occlusion(d,(.5,.5))
    with pytest.raises(ValueError):relative_occlusion(np.ones_like(d),(.2,.5))
    with pytest.raises(ValueError):place_layer(bg,asset,[[0,0],[0,0],[0,0],[0,0]])

def test_memory_geometry_and_ambiguity():
    rng=np.random.default_rng(7);im=rng.integers(0,255,(280,280,3),dtype=np.uint8);im=cv.GaussianBlur(im,(3,3),0);m=CharacterMemory();m.enroll('prop',im)
    a=cv.getRotationMatrix2D((140,140),12,.85);q=cv.warpAffine(im,a,(280,280));assert m.query(q)['template']=='prop'
    assert m.query(np.zeros_like(im)) is None;assert m.query(rng.integers(0,255,im.shape,dtype=np.uint8)) is None
    m.enroll('ambiguous',im);assert m.query(q) is None

def test_story_clock():
    rows=story_plan(100,(0,12,'intro',4),(85,15,'end',10),(0,100,'performance',20),[(40,10,'story',2)])
    assert rows==[(0,12,'intro',4),(12,28,'performance',32),(40,10,'story',2),(50,35,'performance',70),(85,15,'end',10)]
    assert sum(x[1] for x in rows)==100
    with pytest.raises(ValueError):story_plan(100,(0,12,'intro',0),None,(0,100,'p',0),[(10,5,'story',0)])


def test_complete_subject_and_depth_visibility():
    from studio_mv_scene import DepthPlacement,title_asset
    f=np.full((120,160,3),100,np.uint8);a=np.zeros(f.shape[:2],np.float32);a[20:,40:110]=1
    with pytest.raises(ValueError,match='boundary'):SelectedMatte(require_complete=True).update(f,a)
    d=np.full(f.shape[:2],.3,np.float32);d[:,80:]=.9
    art=np.full((40,40,4),255,np.uint8);p=DepthPlacement();q=[[40,20],[120,20],[120,90],[40,90]]
    result,info,_=p.update(f,d,(.2,.5),art,q);assert .45<info['visible_ink']<.55;assert np.array_equal(result[:,80:],f[:,80:])
    with pytest.raises(ValueError):p.update(f,d,(.2,.5),art,[[90,20],[150,20],[150,90],[90,90]])
    with pytest.raises(ValueError):p.update(f,d,(.2,.5),art,q)
    assert not title_asset(art,0)[:,:,3].any();assert np.array_equal(title_asset(art,1),art)
    assert 0<title_asset(art,.5)[:,:,3].sum()<art[:,:,3].sum()
