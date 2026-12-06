import numpy as np
from studio_mv_scene import DepthPlacement

def test_coverage_only_matches_render_dispatch():
    h,w=180,320
    frame=np.full((h,w,3),75,np.uint8)
    d=np.full((h,w),.3,np.float32);d[:,210:]=.8
    asset=np.full((40,60,4),255,np.uint8)
    quad=[[80,30],[270,30],[270,140],[80,140]]
    old=DepthPlacement();new=DepthPlacement()
    picture,report,occ=old.update(frame,d,[.2,.3],asset,quad)
    skipped,metrics,mask=new.update(frame,d,[.2,.3],asset,quad,render=False)
    assert picture.shape==frame.shape and skipped is None
    assert report==metrics and new.previous==old.previous
    np.testing.assert_array_equal(occ,mask)
