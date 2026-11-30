import io, json, shutil, hashlib
import pytest
from PIL import Image, ImageDraw
from studio_mv_sprite_atlas import atlas_frames
from studio_mv_scene_editor import DEFAULT, LEGACY_FIELDS
from test_scene_editor_v23 import setup_app, png
from fastapi.testclient import TestClient


def animated_png():
    im=Image.new('RGBA',(192,96));d=ImageDraw.Draw(im)
    for i in range(6):
        x=i%3*64;y=i//3*48
        d.rectangle((x+10+i,y+4,x+34+i,y+40),fill=(230,40,30,255))
    b=io.BytesIO();im.save(b,format='PNG');return b.getvalue()


def test_atlas_registration_and_invalid(tmp_path):
    p=tmp_path/'atlas.png';p.write_bytes(animated_png())
    files,reg=atlas_frames(p,3,2,6,folder=tmp_path)
    assert len(files)==6 and reg==[10,4,40,41]
    assert len(set(hashlib.sha256(open(f,'rb').read()).hexdigest() for f in files))==6
    assert all(Image.open(f).size==(64,48) for f in files)
    for c,r,n in [(3,2,12),(5,2,10),(3,5,15)]:
        with pytest.raises(ValueError):atlas_frames(p,c,r,n)
    im=Image.new('RGBA',(192,96));im.save(p)
    with pytest.raises(ValueError,match='visible'):atlas_frames(p,3,2,6)


def test_atlas_camera_legacy_api(tmp_path):
    calls=[]
    def controlled(recipe,dest,**kw):
        cfg=recipe['layers']['original'];calls.append(cfg)
        if 'sprites' in cfg:
            assert len(cfg['sprites'])==6 and cfg['registration']==[10,4,40,41]
            assert all(Image.open(f).size==(64,48) for f in cfg['sprites'])
        shutil.copyfile(recipe['sources']['original'],dest);return {'frames':recipe['frames']}
    app,jobs,errors=setup_app(tmp_path,controlled);c=TestClient(app);u='/api/projects/test/scene-shot'
    a=c.post(u+'/asset',files={'file':('still.png',png(),'image/png')}).json()['asset']
    legacy={k:DEFAULT[k] for k in LEGACY_FIELDS};legacy['asset']=a
    folder=tmp_path/'participant-shots';(folder/'state.json').write_text(json.dumps(dict(revision=2,scene=legacy,undo=[None],redo=[])))
    got=c.get(u).json();assert got['scene']['camera']==0 and got['scene']['columns']==1
    assert c.post(u+'/edit',json={'revision':2,'op':'save','scene':got['scene']}).json()['revision']==2
    a=c.post(u+'/asset',files={'file':('atlas.png',animated_png(),'image/png')}).json()['asset']
    s={**DEFAULT,'asset':a,'frames':6,'camera':1,'columns':3,'rows':2}
    for bad in ({**s,'frames':7},{**s,'track_x':.7},{**s,'track_w':.1},{**s,'camera':True}):
        assert c.post(u+'/edit',json={'revision':2,'op':'save','scene':bad}).status_code==422
    assert c.post(u+'/edit',json={'revision':2,'op':'save','scene':s}).json()['revision']==3
    assert c.post(u+'/edit',json={'revision':3,'op':'undo'}).json()['scene']['camera']==0
    assert c.post(u+'/edit',json={'revision':4,'op':'redo'}).json()['scene']==s
    r=c.post(u+'/render',json={'revision':5,'quality':'preview'});assert r.status_code==200,r.text
    assert jobs[r.json()['job_id']]['status']=='done',errors
    assert calls[-1]['track_region']==[.1,.6,.6,.35] and 'asset' not in calls[-1]
    assert not list(folder.glob('.shot-*'))
    r=c.post(u+'/render',json={'revision':5,'quality':'native'});assert r.status_code==200,r.text
    assert jobs[r.json()['job_id']]['status']=='done',errors
    assert jobs[r.json()['job_id']]['outputs']['quality']=='native'


def test_edge_matte_known_composite():
    import cv2 as cv
    import numpy as np
    from studio_mv_edge_matte import refine_edge
    truth=np.zeros((100,120),np.float32);truth[20:80,35:85]=1
    truth=cv.GaussianBlur(truth,(9,9),1.5)
    fg=np.array([25,45,150],np.float32);bg=np.array([240,230,210],np.float32)
    frame=np.rint(truth[:,:,None]*fg+(1-truth[:,:,None])*bg).astype(np.uint8)
    initial=cv.GaussianBlur((truth>.10).astype(np.float32),(3,3),.65)
    cleaned,a,report=refine_edge(frame,initial)
    old=frame.astype(np.float32)*initial[:,:,None];new=cleaned.astype(np.float32)*a[:,:,None];target=truth[:,:,None]*fg
    assert np.mean(np.abs(a-truth))<np.mean(np.abs(initial-truth))*.65
    assert np.mean(np.abs(new-target))<np.mean(np.abs(old-target))*.65
    assert np.array_equal(cleaned[35:65,45:75],frame[35:65,45:75])
    assert np.array_equal(a[:10],initial[:10]) and report['trusted_fraction']>.5
