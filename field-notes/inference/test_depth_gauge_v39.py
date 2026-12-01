import numpy as np
from studio_mv_depth_gauge import align_current


def fixture():
    y,x=np.mgrid[0:120,0:160];d=(.18+.45*x/159+.18*y/119).astype(np.float32);return d,np.ones_like(d,bool)


def test_scale_recovery():
    d,v=fixture();a=(d-.11)/.8;z,r=align_current(a,d,v);assert np.max(np.abs(z-d))<1e-5
    assert abs(r['gain']-.8)<1e-5 and abs(r['offset']-.11)<1e-5


def test_robust_to_local_outliers():
    d,v=fixture();a=(d-.11)/.8;a[10:35,15:45]+=.16;z,r=align_current(a,d,v);assert np.mean(abs(z-d))<.012
    assert r['inlier_fraction']>.9


def test_refuses_one_region():
    d,v=fixture();v[:]=False;v[:60,:80]=True;assert align_current(d,d,v) is None


def test_refuses_flat_or_inverted():
    d,v=fixture();assert align_current(np.full_like(d,.5),d,v) is None;assert align_current(1-d,d,v) is None


def test_no_temporal_copy():
    d,v=fixture();a=d.copy();a[40:60,45:65]+=.2;z,r=align_current(a,d,v);assert z[50,50]>d[50,50]+.18
