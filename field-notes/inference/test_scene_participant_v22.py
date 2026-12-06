import numpy as np
import pytest
from studio_mv_participant import Participant,motion_at


def fixture():
    bg=np.full((120,160,3),90,np.uint8);d=np.full(bg.shape[:2],.4,np.float32);d[:20]=.1;d[40:85,75:90]=.9
    asset=np.zeros((70,50,4),np.uint8);asset[10:60,10:40,:]=(25,30,230,255)
    return bg,d,asset


def test_motion_clock():
    keys=[[0,.3,.8,.4],[10,.7,.8,.4]]
    assert np.allclose(motion_at(keys,5),(.5,.8,.4))
    assert motion_at(keys,0)==tuple(keys[0][1:])
    with pytest.raises(ValueError):motion_at(keys,11)
    with pytest.raises(ValueError):motion_at(keys[::-1],5)


def test_contact_occlusion_and_color():
    bg,d,asset=fixture();p=Participant();out,r=p.render(bg,d,asset,(.5,.8,.5),(.25,.8),shadow=.5,light=0)
    assert np.array_equal(out[40:85,75:90],bg[40:85,75:90])
    assert out[60,65,2]==230 and out[98,80,0]<90 and .3<r['visible']<.9
    assert np.array_equal(Participant().render(bg,d,asset,(.5,.8,.5),(.25,.8),opacity=0)[0],bg)
    warm=bg.copy();warm[:]=(50,80,150)
    lit,r=Participant().render(warm,d,asset,(.5,.8,.5),(.25,.8),light=1,shadow=0)
    assert r['light_gain'][2]>r['light_gain'][0] and abs(int(lit[60,65,2])-230*r['light_gain'][2])<=1 and lit[60,65,0]<25


def test_fail_closed():
    bg,d,asset=fixture();p=Participant();p.render(bg,d,asset,(.5,.8,.5),(.25,.8))
    with pytest.raises(ValueError,match='cut'):p.render(255-bg,d,asset,(.5,.8,.5),(.25,.8))
    with pytest.raises(ValueError,match='already rejected'):p.render(bg,d,asset,(.5,.8,.5),(.25,.8))
    with pytest.raises(ValueError,match='clip'):Participant().render(bg,d,asset,(.02,.8,.5),(.25,.8))
    d[92:101,38:42]=.9
    with pytest.raises(ValueError,match='Ambiguous'):Participant().render(bg,d,asset,(.5,.8,.5),(.25,.8))


def test_registered_sprite():
    bg,d,asset=fixture();asset2=np.roll(asset,2,axis=1)
    a,_=Participant().render(bg,d,asset,(.35,.8,.5),(.25,.8),shadow=0,light=0,registration=[5,5,45,65])
    b,_=Participant().render(bg,d,asset2,(.35,.8,.5),(.25,.8),shadow=0,light=0,registration=[5,5,45,65])
    assert np.where(b[:,:,2]>200)[1].mean()>np.where(a[:,:,2]>200)[1].mean()
    with pytest.raises(ValueError,match='outside registration'):Participant().render(bg,d,asset,(.5,.8,.5),(.25,.8),registration=[15,5,45,65])
    p=Participant();p.render(bg,d,asset,(.35,.8,.5),(.25,.8),registration=[5,5,45,65])
    with pytest.raises(ValueError,match='registration changed'):p.render(bg,d,asset,(.35,.8,.5),(.25,.8),registration=[5,4,45,65])
