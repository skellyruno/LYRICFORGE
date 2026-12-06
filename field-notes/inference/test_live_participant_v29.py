import hashlib
import subprocess
import numpy as np
import cv2 as cv
import pytest
from PIL import Image, ImageDraw
from studio_mv_live_participant import artworks, clock, config, validate, render
from studio_mv_scene_editor import DEFAULT


def fixture(tmp_path):
    folder=tmp_path/'participant-shots';folder.mkdir()
    im=Image.new('RGBA',(4*48,2*64));d=ImageDraw.Draw(im)
    for i in range(8):
        x,y=i%4*48,i//4*64;d.rectangle((x+10+i,y+6,x+28+i,y+55),fill=(245,60,20,255))
    p=folder/'sprite.png';im.save(p);name=hashlib.sha256(p.read_bytes()).hexdigest()+'.png';p.rename(folder/name)
    scene={**DEFAULT,'asset':name,'frames':8,'columns':4,'rows':2,'start':1/3,'x':.35,'end_x':.4,'y':.8,'end_y':.8,'anchor_x':.2,'anchor_y':.8,'shadow':0,'light':0}
    assets={'source':{'duration':2},**artworks(tmp_path)}
    layer={'id':'live-test','kind':'participant','at':10,'length':10,**config({'scene':scene})}
    state={'base':{'pieces':[{'asset':'source','start':0,'length':60}]},'layers':[layer],'transitions':[]}
    return state,layer,assets


def test_live_participant_validation(tmp_path):
    state,layer,assets=fixture(tmp_path)
    assert clock(layer['scene'])==(10,10)
    assert validate(state,layer,assets)==layer['scene']
    with pytest.raises(ValueError,match='intact'):validate(state,{**layer,'at':11},assets)
    with pytest.raises(ValueError,match='length'):validate(state,{**layer,'length':9},assets)
    for change in ({'frames':13},{'frames':124},{'start':.123}):
        with pytest.raises(ValueError):clock({**layer['scene'],**change})
    state['layers'].append({'id':'other','kind':'visual','at':19,'length':2})
    with pytest.raises(ValueError,match='overlap'):validate(state,layer,assets)
    state['layers'].pop();state['transitions']=[{'at':20,'half':2}]
    with pytest.raises(ValueError,match='transition'):validate(state,layer,assets)
    state['transitions']=[];state['base']['pieces']=[{'asset':'source','start':0,'length':15},{'asset':'source','start':15,'length':45}]
    with pytest.raises(ValueError,match='intact'):validate(state,layer,assets)
    assets[layer['asset']]['path'].write_bytes(b'changed');assert not artworks(tmp_path)
    with pytest.raises(ValueError):validate(state,layer,assets)


def test_live_participant_render(tmp_path):
    state,layer,assets=fixture(tmp_path);validate(state,layer,assets)
    source=tmp_path/'base.mp4';target=tmp_path/'live.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=gray:size=320x180:rate=30','-t','2','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(source)],check=True,timeout=30)
    class Depth:
        def infer(self,frame):
            h,w=frame.shape[:2];d=np.full((h,w),.4,np.float32);d[:h//5]=.1;d[h//4:h//2,w*3//4:]=.9;return d
    before=source.read_bytes();report=render(source,layer,assets,target,320,180,depth_factory=Depth)
    assert report['frames']==10 and report['fps']==30
    cap=cv.VideoCapture(str(target));frames=[]
    while True:
        ok,f=cap.read()
        if not ok:break
        frames.append(f)
    cap.release();assert len(frames)==10
    assert np.where(frames[-1][:,:,2]>200)[1].mean()>np.where(frames[0][:,:,2]>200)[1].mean()+5
    assert source.read_bytes()==before
    old=target.read_bytes()
    with pytest.raises(ValueError,match='landscape'):render(source,layer,assets,target,180,320,depth_factory=Depth)
    assert target.read_bytes()==old


def test_live_participant_sequence_roundtrip(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from test_tracked_sequence_ui import make_app
    import studio_sequence as seq
    import studio_sequence_render as renderer
    import studio_mv_live_participant as live
    state,layer,art=fixture(tmp_path)
    app=make_app(tmp_path);c=TestClient(app);url='/api/projects/test/sequence'
    source=tmp_path/'source.mp4';before=source.read_bytes()
    def edit(rev,action):return c.post(url+'/edit',json={'revision':rev,'action':action})
    assert c.get(url).json()['revision']==0
    r=edit(0,{'op':'put','layer':layer});assert r.status_code==200,r.text
    assert r.json()['state']['layers'][0]==layer
    changed={**layer,'scene':{**layer['scene'],'end_x':.42}}
    assert edit(0,{'op':'put','layer':changed}).status_code==409
    r=edit(1,{'op':'put','layer':changed});assert r.status_code==200,r.text
    assert edit(2,{'op':'undo'}).json()['state']['layers'][0]==layer
    assert edit(3,{'op':'redo'}).json()['state']['layers'][0]==changed
    assert c.get(url).json()['state']['layers'][0]==changed
    media={'source':{'path':source,'duration':2.,'has_video':True,'has_audio':False},**live.artworks(tmp_path)}
    store=seq.Store(tmp_path,media);saved=store.snapshot(4)
    class Depth:
        def infer(self,frame):
            h,w=frame.shape[:2];d=np.full((h,w),.4,np.float32);d[:h//5]=.1;d[h//4:h//2,w*3//4:]=.9;return d
    real=live.render
    monkeypatch.setattr(live,'render',lambda *a,**kw:real(*a,**kw,depth_factory=Depth))
    target=tmp_path/'sequence-live.mp4';report=renderer.render(saved,media,target,width=640,height=360,encoder='cpu')
    assert report['review']['frames']==60 and report['participants'][0]['frames']==10
    cap=cv.VideoCapture(str(target));frames=[]
    while True:
        ok,f=cap.read()
        if not ok:break
        frames.append(f)
    cap.release();assert len(frames)==60
    # Bright red artwork exists only during its actual sequence interval.
    def red(f):return int(np.count_nonzero((f[:,:,2]>210)&(f[:,:,1]<90)&(f[:,:,0]<70)))
    assert red(frames[14])>red(frames[0])+100
    assert source.read_bytes()==before
    media[layer['asset']]['path'].write_bytes(b'changed');assert c.get(url).json()['media_error']
