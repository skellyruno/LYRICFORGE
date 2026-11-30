import numpy as np
import pytest
from studio_mv_anchor_preflight import evaluate,anchor_evidence
from studio_mv_participant import Participant


def test_anchor_preflight_rejects_discontinuity():
    d=np.full((180,320),.4,np.float32);d[:30]=.1;d[:,160:]=.8
    paths=[((.5,.7),[(.5,.7)]*8),((.4,.7),[(.4,.7)]*8)]
    rows=evaluate([d]*8,paths)
    assert not rows[0]['accepted'] and not rows[0]['spatial_eligible'] and rows[0]['failed_frames']==8
    assert rows[0]['first_failure']=={'frame':0,'reason':'ambiguous depth'}
    assert rows[1]['accepted'] and rows[1]['min_support']>=32
    # Existing compositor rejects the identical bad anchor; good anchor works.
    frame=np.full((180,320,3),150,np.uint8);art=np.full((60,40,4),255,np.uint8)
    with pytest.raises(ValueError,match='Ambiguous participant anchor'):Participant().render(frame,d,art,(.4,.8,.4),(.5,.7))
    _,r=Participant().render(frame,d,art,(.4,.8,.4),(.4,.7))
    assert r['depth']==pytest.approx(anchor_evidence(d,(.4,.7))[0])


def test_anchor_preflight_temporal_and_cancel():
    d=np.full((180,320),.4,np.float32);d[:30]=.1;d[:,220:]=.8
    e=d.copy();e[70:160,70:150]=.6
    paths=[((.35,.7),[(.35,.7)]*8)]
    r=evaluate([d]*4+[e]*4,paths)[0]
    assert not r['accepted'] and r['spatial_eligible'] and r['temporal_warning_frames']==1
    assert r['first_failure']=={'frame':4,'reason':'unstable relative depth'}
    with pytest.raises(ValueError,match='Incomplete'):evaluate([d]*7,paths)
    def cancel():raise RuntimeError('Cancelled')
    with pytest.raises(RuntimeError,match='Cancelled'):evaluate([d]*8,paths,cancel=cancel)


def test_anchor_preflight_tracked_video(tmp_path,monkeypatch):
    import cv2 as cv
    import subprocess
    import studio_planar_track as tracker
    from studio_mv_anchor_preflight import preflight
    path=tmp_path/'plate.mp4';rng=np.random.default_rng(34)
    im=cv.GaussianBlur(rng.integers(30,180,(180,320,3),np.uint8),(3,3),0)
    frames=[cv.warpAffine(im,np.float32([[1,0,i*.15],[0,1,0]]),(320,180),borderMode=cv.BORDER_REFLECT) for i in range(12)]
    subprocess.run(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','320x180','-r','30','-i','pipe:0','-an','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(path)],input=b''.join(f.tobytes() for f in frames),check=True,timeout=30)
    class Depth:
        def infer(self,frame):
            h,w=frame.shape[:2];d=np.full((h,w),.4,np.float32);d[:h//5]=.1;d[:,3*w//4:]=.9;return d
    original=tracker.track;calls=[]
    def count(*args,**kw):calls.append(1);return original(*args,**kw)
    monkeypatch.setattr(tracker,'track',count)
    before=path.read_bytes();r=preflight(path,0,12,30,[.15,.2,.7,.65],[[0,.4,.7,.3],[11,.4,.7,.3]],[.4,.65],alternatives=[(.42,.65),(.4,.68)],depth_factory=Depth)
    assert r['frames']==12 and len(calls)==1 and len(r['candidates'])==3
    assert all(c['accepted'] and c['spatial_eligible'] for c in r['candidates'])
    assert r['requested']==[.4,.65] and r['candidates'][0]['distance']==0
    assert path.read_bytes()==before
    with pytest.raises(ValueError,match='near selected'):preflight(path,0,12,30,[.15,.2,.7,.65],[[0,.4,.7,.3],[11,.4,.7,.3]],[.4,.65],alternatives=[(.8,.65)],depth_factory=Depth)
    assert len(calls)==1
