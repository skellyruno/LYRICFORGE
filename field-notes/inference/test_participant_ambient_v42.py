import numpy as np
import pytest
from studio_mv_participant import Participant


def fixture():
    f=np.full((180,320,3),100,np.uint8);f[:,:160]=65;f[:,160:]=145
    d=np.full(f.shape[:2],.4,np.float32);d[:15]=.1;d[65:100,150:166]=.9
    art=np.zeros((100,100,4),np.uint8);art[4:96,4:96]=[200,200,200,255];art[4:8,4:96,3]=128
    return f,d,art


def test_spatial_ambient_and_protected_foreground():
    f,d,art=fixture();args=dict(placement=(.5,.8,.64),anchor=(.32,.8),shadow=.25,light=1,exposure_match=True)
    a,old=Participant().render(f,d,art,**args)
    b,new=Participant().render(f,d,art,ambient_relight=True,**args)
    assert new['ambient_field']['supported_fraction']>.8
    assert new['ambient_field']['gain_min']>=.99 and new['ambient_field']['gain_max']>1.1
    assert np.array_equal(b[d>.8],f[d>.8])
    assert b[55,200].mean()>a[55,200].mean()+5
    assert a[55,200].mean()==a[55,125].mean()
    assert old['visible']==new['visible'] and 'ambient_field' not in old


def test_zero_opacity_identity_and_mode_consistency():
    f,d,art=fixture();args=dict(placement=(.5,.8,.5),anchor=(.3,.8),exposure_match=True)
    p=Participant();out,_=p.render(f,d,art,opacity=0,ambient_relight=True,**args)
    np.testing.assert_array_equal(out,f)
    with pytest.raises(ValueError,match='ambient relighting'):p.render(f,d,art,**args)
    with pytest.raises(ValueError,match='ambient relighting'):Participant().render(f,d,art,(.5,.8,.5),(.3,.8),ambient_relight=True)


def test_light_disabled_does_not_modify_opaque_art():
    f,d,art=fixture();out,r=Participant().render(f,d,art,(.5,.8,.5),(.3,.8),shadow=0,light=0,exposure_match=True,ambient_relight=True)
    np.testing.assert_array_equal(out[60,130],art[50,50,:3]);assert r['ambient_field']['supported_fraction']==0
