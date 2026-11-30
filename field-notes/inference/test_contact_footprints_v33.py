import numpy as np
from studio_mv_participant import Participant,contact_footprints


def fixture():
    frame=np.full((180,320,3),160,np.uint8);depth=np.full((180,320),.4,np.float32);depth[:24]=.1
    asset=np.zeros((100,80,4),np.uint8)
    asset[5:52,20:60]=[60,80,200,255]
    asset[50:90,12:26]=[60,80,200,255]
    asset[50:90,53:68]=[60,80,200,255]
    asset[95,40]=[60,80,200,40]
    return frame,depth,asset


def test_footprint_geometry_and_raised_limb():
    _,_,art=fixture();a=art[:,:,3].astype(np.float32)/255
    points=contact_footprints(a);assert len(points)==2
    assert points[0][0]<26 and points[1][0]>53
    assert all(y==89 for _,y,_,_ in points)
    art[75:,:,:][:,53:68]=0
    assert len(contact_footprints(art[:,:,3].astype(np.float32)/255))==1


def test_footprint_shadow_ground_and_default():
    frame,depth,art=fixture();opts=dict(shadow=.5,light=0,registration=[0,0,80,100]);pos=(.5,.8,.5);anchor=(.3,.8)
    unchanged,_=Participant().render(frame,depth,art,pos,anchor,**opts)
    # Legacy default is checked against its measured pixels (avoid platform-specific
    # resize rounding in a full-image checksum).
    assert abs(float(unchanged[145,160].mean())-84)<=1 and abs(float(unchanged[145,141].mean())-110)<=1
    new,m=Participant().render(frame,depth,art,pos,anchor,contact_lock=True,**opts)
    assert m['contact_footprints']==2
    # The gap between the two feet is no longer the darkest part of the shadow.
    y=145;left=round(160-36+19*.9);right=round(160-36+60*.9)
    assert new[y,160].mean()>99
    assert new[y,left].mean()<new[y,160].mean()-15
    assert new[y,right].mean()<new[y,160].mean()-15
    # A foreground obstacle is never darkened by the contact shadow.
    depth[143:151,left-5:left+5]=.95
    blocked,_=Participant().render(frame,depth,art,pos,anchor,contact_lock=True,**opts)
    assert np.array_equal(blocked[145,left],frame[145,left])


def test_contact_resize_rounding_and_invalid_alpha():
    import pytest
    _,_,art=fixture();alpha=art[:,:,3].astype(np.float32)/255
    alpha[alpha==1]=np.nextafter(np.float32(1),np.float32(2))
    assert len(contact_footprints(alpha))==2
    alpha[20,30]=1.01
    with pytest.raises(ValueError,match='Invalid contact'):contact_footprints(alpha)


def test_contact_footprint_render_report(tmp_path):
    import subprocess
    import cv2 as cv
    from studio_mv_scene_render import render_recipe
    src=tmp_path/'base.mp4';dest=tmp_path/'rendered.mp4';art=tmp_path/'sprite.png'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=gray:size=320x180:rate=24','-frames:v','6','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(src)],check=True,timeout=30)
    _,_,sprite=fixture();assert cv.imwrite(str(art),sprite)
    class Depth:
        def infer(self,frame):
            h,w=frame.shape[:2];d=np.full((h,w),.4,np.float32);d[:h//6]=.1;return d
    recipe=dict(fps=24,frames=6,size=[320,180],sources={'base':str(src)},performance=[0,6,'base',0],layers={'base':dict(mode='participant',sprites=[str(art)]*6,registration=[0,0,80,100],motion=[[0,.5,.8,.5],[5,.5,.8,.5]],depth_anchor=[.3,.8],contact_lock=True,shadow=.5,light=0)})
    before=src.read_bytes();report=render_recipe(recipe,dest,depth_factory=Depth)
    assert report['frames']==6 and report['shots'][0]['min_contact_footprints']==2 and report['shots'][0]['max_contact_footprints']==2
    assert src.read_bytes()==before
