import cv2,numpy as np,pytest,subprocess
import studio_sequence as seq
import studio_tracked_graphic as graphic
from studio_planar_track import track
from studio_tracking_discovery import propose
from test_tracked_graphic import footage

def jpeg(img):return cv2.imencode('.jpg',img)[1].tobytes()

def test_discover_surface_and_blank():
    rng=np.random.default_rng(7);img=np.zeros((360,640),np.uint8)
    img[90:250,160:440]=rng.integers(0,255,(160,280),dtype=np.uint8)
    rows=propose(jpeg(img),'surface')
    assert 1<=len(rows)<=5 and rows[0]['features']>=20
    assert propose(jpeg(np.zeros_like(img)),'surface')==[]
    assert propose(jpeg(img),'moving',jpeg(img))==[]

def test_moving_detail_camera_compensation():
    rng=np.random.default_rng(8)
    bg=rng.integers(10,150,(360,640),dtype=np.uint8);patch=rng.integers(130,255,(110,170),dtype=np.uint8)
    a=bg.copy();a[120:230,230:400]=patch
    b=bg.copy();b[120:230,240:410]=patch
    b=cv2.warpAffine(b,np.float32([[1,0,3],[0,1,2]]),(640,360))
    rows=propose(jpeg(a),'moving',jpeg(b))
    assert rows
    assert all('Moving detail' in r['label'] for r in rows)
    pure=cv2.warpAffine(a,np.float32([[1,0,3],[0,1,2]]),(640,360))
    assert propose(jpeg(a),'moving',jpeg(pure))==[]

def test_longer_track(tmp_path):
    raw=tmp_path/'raw.mp4';footage(raw,mode='similarity')
    path=tmp_path/'long.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(raw),'-vf','tpad=stop_mode=clone:stop_duration=11','-c:v','libx264','-threads','2',str(path)],check=True)
    result=track(path,0,13,[.16,.20,.58,.56],mode='similarity')
    assert len(result['frames'])==390 and result['frames'][-1]['confidence']>=.65

def test_ripple_tracks(tmp_path):
    p=tmp_path/'source.mp4';p.write_bytes(b'fixture')
    q=tmp_path/'cutaway.mp4';q.write_bytes(b'cutaway fixture')
    a={'source':dict(path=p,duration=40.,has_video=True,has_audio=True),'cutaway':dict(path=q,duration=40.,has_video=True,has_audio=True)}
    s=seq.initial(a)
    def put(s,at=150,length=120,id='track'):
        return seq.apply(s,{'op':'put','layer':dict(id=id,kind='tracked',at=at,length=length,region=[.1,.1,.3,.3])},a)
    s=put(s)
    shifted=seq.apply(s,{'op':'ripple','instruction':'cut 1 to 2'},a)
    assert shifted['layers'][0]['at']==120 and shifted['layers'][0]['region']==s['layers'][0]['region']
    assert graphic.preview_source(shifted,120)==graphic.preview_source(s,150)
    inserted=seq.apply(s,{'op':'ripple','instruction':'insert cutaway at 1 for 1 muted'},a)
    assert inserted['layers'][0]['at']==180 and graphic.preview_source(inserted,180)==graphic.preview_source(s,150)
    trimmed=seq.apply(s,{'op':'ripple','instruction':'cut 8 to 10'},a)
    assert trimmed['layers'][0]['length']==90
    gone=seq.apply(s,{'op':'ripple','instruction':'cut 4 to 10'},a)
    assert gone['layers']==[] and 'Removed tracked' in gone['ripple_report'][0]
    for instruction,message in [('cut 4 to 6','tracking anchor'),('cut 6 to 7','tracking anchor'),('insert cutaway at 6 for 1 muted','splits a tracked shot'),('replace 5 to 7 with cutaway from 10 keep audio','Replacement intersects')]:
        with pytest.raises(ValueError,match=message):seq.apply(s,{'op':'ripple','instruction':instruction},a)
    for i in range(7):s=put(s,at=i*30,length=30,id='track-'+str(i))
    assert len(s['layers'])==8
    with pytest.raises(ValueError,match='Tracking budget'):put(s,id='ninth')

def test_decal_frames(tmp_path):
    raw=tmp_path/'raw.mp4';footage(raw)
    layer=dict(at=0,length=60,region=[.16,.20,.58,.56],style='decal',mode='perspective',aspect='landscape',text='SKELL')
    report=graphic.write_frames(raw,tmp_path/'decal',layer,640,360)
    assert report['frames']==60
    first=cv2.imread(str(tmp_path/'decal/0000.png'),-1);last=cv2.imread(str(tmp_path/'decal/0059.png'),-1)
    assert first[:,:,3].max()>110 and not np.array_equal(first,last)


def test_continuous_discovery_screen(tmp_path):
    from pathlib import Path
    raw=tmp_path/'raw.mp4';footage(raw)
    assets={'source':dict(path=raw,duration=2.,has_video=True,has_audio=False)}
    state=seq.initial(assets);picture=graphic.preview_frame(state,assets,0,640,360)
    image,rows,count,message=graphic.discover(state,assets,0,640,360,'surface',picture,60)
    assert image.startswith(b'\xff\xd8') and rows and count==45 and not message
    assert all(r['checked_frames']==45 and r['min_confidence']>=.65 for r in rows)
    raw2=tmp_path/'cut.mp4';footage(raw2,cut=True)
    assets={'source':dict(path=raw2,duration=2.,has_video=True,has_audio=False)}
    state=seq.initial(assets);picture=graphic.preview_frame(state,assets,15,640,360)
    _,rows,count,message=graphic.discover(state,assets,15,640,360,'surface',picture,45)
    assert count==45 and not rows and 'continuous tracking check' in message
