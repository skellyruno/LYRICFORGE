import cv2 as cv
import numpy as np
import pytest
from studio_mv_ground import receiver
from studio_mv_participant import Participant


def scene():
    d=np.full((120,180),.8,np.float32);d[60:,:72]=.4;d[60:,82:]=.4
    return d


def test_receiver_excludes_disconnected_same_depth():
    d=scene();m,r=receiver(d,.4,[(40,60,20,20)],(0,0),(100,50))
    assert m[90,40]==1 and m[90,100]==0 and m[50,40]==0
    assert r['min_foot_support']==1 and r['footprints']==1


def test_contact_conflict_and_missing():
    d=scene()
    with pytest.raises(ValueError,match='disagree'):receiver(d,.4,[(40,60,20,20),(110,60,20,20)],(0,0),(100,120))
    with pytest.raises(ValueError,match='Insufficient'):receiver(d,.4,[(76,60,5,20)],(0,0),(100,50))
    with pytest.raises(ValueError,match='No supported'):receiver(d,.4,[],(0,0),(100,50))


def test_receiver_feather_is_inside():
    d=scene();m,_=receiver(d,.4,[(40,60,20,20)],(0,0),(100,50));assert np.all(m[d>.5]==0);assert 0<m[60,40]<1


def fixture():
    f=np.full((180,320,3),100,np.uint8);d=np.full(f.shape[:2],.4,np.float32);d[:20]=.1;d[142:,175:181]=.9
    art=np.zeros((80,60,4),np.uint8);art[4:76,4:56]=[160,160,160,255]
    return f,d,art


def test_participant_contact_blocks_detached_shadow():
    f,d,art=fixture();args=dict(placement=(.43,.8,.40),anchor=(.3,.8),shadow=.5,light=0)
    # Divide all of the receiver region, including above contact, into two components.
    d[:,157:163]=.9
    a,old=Participant().render(f,d,art,**args);b,new=Participant().render(f,d,art,ground_contact=True,**args)
    assert old['contact_support']>new['contact_support'] and new['ground_contact']['min_foot_support']>.55
    assert a[146,166,0]<100 and b[146,166,0]==100
    assert np.array_equal(b[:,157:163],f[:,157:163])


def test_fail_closed_and_settings():
    f,d,art=fixture();d[141:155,95:180]=.8
    p=Participant();args=dict(placement=(.43,.8,.40),anchor=(.25,.8),shadow=.5,light=0,ground_contact=True)
    with pytest.raises(ValueError,match='Insufficient connected'):p.render(f,d,art,**args)
    with pytest.raises(ValueError,match='already rejected'):p.render(f,d,art,**args)
    with pytest.raises(ValueError,match='ground contact'):Participant().render(f,d,art,**{**args,'shadow':0})


@pytest.mark.parametrize('mode',[0,1,2])
def test_default_matches_explicit_false(mode):
    f,d,art=fixture();a=Participant();b=Participant()
    for i in range(4):
        f=np.clip(f.astype(np.int16)+i,0,255).astype(np.uint8)
        args=dict(placement=(.43+i*.005,.8,.4),anchor=(.25,.8),shadow=.3,light=.8,exposure_match=mode>0,ambient_relight=mode==2)
        old,om=a.render(f,d,art,**args);new,nm=b.render(f,d,art,ground_contact=False,**args)
        np.testing.assert_array_equal(old,new);assert om==nm


def test_clipped_probe_rejected():
    d=scene()
    with pytest.raises(ValueError,match="outside receiver"):receiver(d,.4,[(1,60,20,20)],(0,0),(100,50))
