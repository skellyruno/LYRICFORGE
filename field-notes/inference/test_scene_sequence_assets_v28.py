import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import pytest
from studio_mv_sequence_assets import assets, publish


def encoded(path, frames=16):
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=320x180:rate=24',
                    '-frames:v',str(frames),'-an','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(path)],
                   check=True,timeout=30)


def test_scene_registry_clock_and_integrity(tmp_path):
    folder=tmp_path/'participant-shots';folder.mkdir();source=tmp_path/'stage.mp4';encoded(source)
    before=source.read_bytes();job='a'*32
    # An incomplete or old unregistered export is not a sequence asset.
    shutil.copyfile(source,folder/('b'*32+'.mp4'));assert assets(tmp_path)=={}
    with pytest.raises(ValueError,match='publication metadata'):
        publish(tmp_path,job,source,frames=16,quality='preview',revision=1,start=0.)
    with pytest.raises(ValueError,match='verify rendered scene clock'):
        publish(tmp_path,job,source,frames=15,quality='native',revision=1,start=0.)
    with pytest.raises(ValueError,match='quality mismatch'):
        publish(tmp_path,job,source,frames=16,quality='1080p',revision=1,start=0.)
    def cancel():raise RuntimeError('Cancelled')
    with pytest.raises(RuntimeError,match='Cancelled'):
        publish(tmp_path,job,source,frames=16,quality='native',revision=1,start=0.,cancel=cancel)
    assert source.read_bytes()==before and assets(tmp_path)=={}
    clip=publish(tmp_path,job,source,frames=16,quality='native',revision=1,start=.5)
    assert clip=={'asset':'scene-'+job,'frames':20} and not source.exists()
    registered=assets(tmp_path);a=registered[clip['asset']]
    assert a['duration']==16/24 and a['approved_range']==[0,20] and not a['has_audio']
    assert a['path'].read_bytes()==before and a['sha256']==hashlib.sha256(before).hexdigest()
    # Neither a repeated job ID nor a modified file is silently accepted.
    source.write_bytes(before)
    with pytest.raises(ValueError,match='already exists'):
        publish(tmp_path,job,source,frames=16,quality='native',revision=1,start=0.)
    assert a['path'].read_bytes()==before
    a['path'].write_bytes(b'changed');assert assets(tmp_path)=={}


def test_scene_registry_editor_export(tmp_path):
    from fastapi.testclient import TestClient
    from test_scene_editor_v23 import setup_app,png,controlled_depth_recipe
    from studio_mv_scene_editor import DEFAULT
    app,jobs,errors=setup_app(tmp_path,controlled_depth_recipe);client=TestClient(app);url='/api/projects/test/scene-shot'
    source=tmp_path/'source.mp4';before=source.read_bytes()
    a=client.post(url+'/asset',files={'file':('sprite.png',png(),'image/png')});assert a.status_code==200,a.text
    scene={**DEFAULT,'asset':a.json()['asset'],'frames':6}
    saved=client.post(url+'/edit',json={'revision':0,'op':'save','scene':scene});assert saved.status_code==200,saved.text
    for quality in ('preview','native'):
        r=client.post(url+'/render',json={'revision':1,'quality':quality});assert r.status_code==200,r.text
        j=jobs[r.json()['job_id']];assert j['status']=='done',errors
        if quality=='preview':assert j['outputs']['sequence_clip'] is None and not assets(tmp_path)
        else:
            clip=j['outputs']['sequence_clip'];assert clip['frames']==7 and clip['asset'] in assets(tmp_path)
    assert source.read_bytes()==before and client.get(url).json()['revision']==1


def test_scene_sequence_saved_roundtrip(tmp_path):
    """Run the real project routers, sequence store, and sequence renderer (CI)."""
    import cv2 as cv
    from fastapi.testclient import TestClient
    from test_scene_editor_v23 import setup_app,png,controlled_depth_recipe
    from test_tracked_sequence_ui import make_app
    from studio_mv_scene_editor import DEFAULT
    import studio_sequence as seq
    import studio_sequence_render as renderer
    app=make_app(tmp_path);app,jobs,errors=setup_app(tmp_path,controlled_depth_recipe,app=app)
    c=TestClient(app);u='/api/projects/test/scene-shot';q='/api/projects/test/sequence';before=(tmp_path/'source.mp4').read_bytes()
    a=c.post(u+'/asset',files={'file':('sprite.png',png(),'image/png')}).json()['asset']
    s={**DEFAULT,'asset':a,'frames':16};assert c.post(u+'/edit',json={'revision':0,'op':'save','scene':s}).status_code==200
    assert c.get(q).json()['revision']==0
    r=c.post(u+'/render',json={'revision':1,'quality':'native'});assert r.status_code==200,r.text
    j=jobs[r.json()['job_id']];assert j['status']=='done',errors
    clip=j['outputs']['sequence_clip'];key=clip['asset'];assert clip['frames']==20
    view=c.get(q).json();assert view['revision']==0 and view['state']['layers']==[]
    asset=next(a for a in view['assets'] if a['id']==key);assert asset['rendered_scene'] and asset['approved_range']==[0,20] and 'path' not in asset
    layer={'id':'participant-test','kind':'visual','asset':key,'at':15,'length':20,'offset':0,'fade':0}
    def edit(rev,action):return c.post(q+'/edit',json={'revision':rev,'action':action})
    assert edit(0,{'op':'put','layer':{**layer,'length':21}}).status_code==422
    r=edit(0,{'op':'put','layer':layer});assert r.status_code==200,r.text
    assert edit(0,{'op':'undo'}).status_code==409
    r=edit(1,{'op':'put','layer':{**layer,'at':18,'length':15,'offset':2}});assert r.status_code==200,r.text
    assert edit(2,{'op':'undo'}).json()['state']['layers'][0]==layer
    assert edit(3,{'op':'undo'}).json()['state']['layers']==[]
    assert edit(4,{'op':'redo'}).json()['state']['layers'][0]==layer
    # Reopen the real persisted sequence and render its picture layer.
    media={'source':{'path':tmp_path/'source.mp4','duration':2.,'has_video':True,'has_audio':False},**assets(tmp_path)}
    store=seq.Store(tmp_path,media);state=store.snapshot(5);target=tmp_path/'sequence-test.mp4'
    report=renderer.render(state,media,target,width=640,height=360,encoder='cpu')
    assert target.is_file() and report['review']['frames']==60
    import numpy as np
    cap=cv.VideoCapture(str(target));count=0;sample={}
    while True:
        ok,frame=cap.read()
        if not ok:break
        if count in (0,25):sample[count]=frame
        count+=1
    cap.release();assert count==60
    def frame_at(path,index):
        reader=cv.VideoCapture(str(path));reader.set(cv.CAP_PROP_POS_FRAMES,index)
        ok,frame=reader.read();reader.release();assert ok
        return frame.astype(np.float32)
    inside=sample[25].astype(np.float32)
    # Verify actual picture content, not merely the number of decoded frames.
    assert np.mean(np.abs(sample[0].astype(np.float32)-frame_at(tmp_path/'source.mp4',0)))<5
    assert np.mean(np.abs(inside-frame_at(media[key]['path'],8)))<np.mean(np.abs(inside-frame_at(tmp_path/'source.mp4',25)))
    shutil.copyfile(target,Path('scene-timeline-proof.mp4'))
    assert (tmp_path/'source.mp4').read_bytes()==before
    media[key]['path'].write_bytes(b'changed');assert c.get(q).json()['media_error']
