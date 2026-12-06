import cv2 as cv
import numpy as np
import pytest
from studio_mv_ambient import AmbientField,linear_over,linear_shadow


def fixture():
    f=np.full((180,320,3),100,np.uint8);f[:,:160]=65;f[:,160:]=145
    d=np.full(f.shape[:2],.4,np.float32);return f,d,(60,25,260,155),np.full(3,100/255,np.float32)


def test_spatial_light_follows_environment():
    f,d,r,c=fixture();g,m=AmbientField().update(f,d,.4,r,c)
    assert g.shape==(130,200,3) and g[:,:40].mean()<.8 and g[:,-40:].mean()>1.2
    assert m['supported_fraction']>.9 and g.min()>=.49 and g.max()<=1.72


def test_depth_excludes_bright_foreground():
    f,d,r,c=fixture();f[:]=100;f[50:100,100:210]=240;d[50:100,100:210]=.9
    g,m=AmbientField().update(f,d,.4,r,c);assert np.max(abs(g-1))<.002


def test_dark_unsupported_returns_uniform():
    f,d,r,c=fixture();a=AmbientField();a.update(f,d,.4,r,c);f[:]=4
    g,m=a.update(f,d,.4,r,c);np.testing.assert_array_equal(g,np.ones_like(g));assert m['supported_fraction']==0


def test_uniform_color_is_neutral():
    f,d,r,c=fixture();f[:]=(80,100,140);c=np.array([80,100,140],np.float32)/255
    g,m=AmbientField().update(f,d,.4,r,c);assert np.max(abs(g-1))<.0001


def test_temporal_fresh_support_and_motion_reset():
    f,d,r,c=fixture();a=AmbientField();a.update(f,d,.4,r,c);f=np.minimum(f.astype(np.int16)+6,255).astype(np.uint8)
    g,_=a.update(f,d,.4,r,c);fresh,_=AmbientField().update(f,d,.4,r,c);assert np.mean(abs(g-fresh))>0
    moved=(90,25,290,155);g,_=a.update(f,d,.4,moved,c);fresh,_=AmbientField().update(f,d,.4,moved,c);np.testing.assert_allclose(g,fresh,atol=1e-6)


def test_linear_alpha_and_shadow():
    base=np.zeros((1,1,3),np.float32);a=np.full((1,1,1),.5,np.float32)
    result=linear_over(base,np.full_like(base,.5),a)
    np.testing.assert_allclose(result,.73535698,atol=1e-6)
    white=np.ones_like(base);np.testing.assert_allclose(linear_shadow(white,a),result,atol=1e-6)
    np.testing.assert_array_equal(linear_over(white,base,a*0),white)
    np.testing.assert_array_equal(linear_shadow(white,a*2),white)


def test_no_color_from_transparent_source():
    base=np.full((2,2,3),.3,np.float32);a=np.zeros((2,2,1),np.float32)
    np.testing.assert_array_equal(linear_over(base,np.ones_like(base),a),base)


@pytest.mark.parametrize('rect',[(-1,2,90,100),(90,30,90,100),(0,0,400,180)])
def test_invalid_field_geometry(rect):
    f,d,r,c=fixture()
    with pytest.raises(ValueError):AmbientField().update(f,d,.4,rect,c)
