import hashlib
import subprocess
import cv2 as cv
import numpy as np
import pytest
from studio_mv_static_surface import StaticSurfaceDepth
from studio_mv_participant import Participant
from studio_mv_scene_render import render_recipe

REGION=[.1,.2,.7,.7]

def frame():
    yy,xx=np.indices((180,320));g=(24+((xx//7+yy//9)%2)*36).astype(np.uint8)
    return cv.cvtColor(g,cv.COLOR_GRAY2BGR)

class Depth:
    def __init__(self):self.calls=0
    def infer(self,f):
        self.calls+=1
        return np.tile(np.linspace(0,1,f.shape[1],dtype=np.float32),(f.shape[0],1))


def test_static_surface_consensus_and_changes():
    f=frame();frames=[f.copy() for _ in range(12)];frames[3][:20,:20]=210
    model=Depth();s=StaticSurfaceDepth(model,frames,REGION)
    for image in frames:s.update(image)
    assert model.calls==4 and s.report()['frames']==12 and min(x['correlation'] for x in s.report()['plate_consensus'])>.99
    a=[f.copy() for _ in range(12)];a[4][60:95,80:115]=200
    with pytest.raises(ValueError,match='changed or is occluded'):StaticSurfaceDepth(Depth(),a,REGION)
    with pytest.raises(ValueError,match='lacks reliable structure'):StaticSurfaceDepth(Depth(),[np.zeros_like(f)]*6,REGION)
    class Disagree(Depth):
        def infer(self,f):
            d=super().infer(f);return 1-d if self.calls==3 else d
    with pytest.raises(ValueError,match='consensus failed'):StaticSurfaceDepth(Disagree(),frames,REGION)
    s=StaticSurfaceDepth(Depth(),frames,REGION);changed=f.copy();changed[80:100,90:120]=220
    with pytest.raises(ValueError,match='changed or is occluded'):s.update(changed)
    changed=f.copy();changed[0,0]=0
    with pytest.raises(ValueError,match='escaped'):s.verify_output(f,changed)
    with pytest.raises(ValueError,match='clock'):s.report()
    def cancel():raise RuntimeError('Cancelled')
    with pytest.raises(RuntimeError,match='Cancelled'):StaticSurfaceDepth(Depth(),frames,REGION,cancel=cancel)


def test_exposure_match_uses_full_artwork():
    f=np.full((180,320,3),20,np.uint8);d=np.full((180,320),.5,np.float32);d[:30]=.1
    art=np.zeros((80,60,4),np.uint8);art[2:78,2:58]=[100,100,100,255];art[2:78,30:58,:3]=240
    args=dict(placement=(.5,.8,.4),anchor=(.4,.8),shadow=0,registration=[0,0,60,80])
    a,_=Participant().render(f,d,art,light=0,**args)
    b,_=Participant().render(f,d,art,light=0,exposure_match=True,**args)
    assert np.array_equal(a,b)
    old,_=Participant().render(f,d,art,light=1,**args)
    new,metrics=Participant().render(f,d,art,light=1,exposure_match=True,**args)
    # Bright right half must participate in reference luminance, not just the left rim.
    assert max(metrics['light_gain'])<.04 and new[100,170].mean()<old[100,170].mean()/2
    art[2:78,30:58,:3]=100
    _,other=Participant().render(f,d,art,light=1,exposure_match=True,**args)
    assert min(other['light_gain'])>max(metrics['light_gain'])*3


def test_static_surface_recipe_and_legacy_state(tmp_path):
    from studio_mv_scene_editor import DEFAULT,V30_FIELDS,validate
    src=tmp_path/'src.mp4';bg=tmp_path/'bg.png';out=tmp_path/'out.mp4'
    cv.imwrite(str(bg),frame());subprocess.run(['ffmpeg','-v','error','-y','-loop','1','-framerate','30','-i',str(bg),'-frames:v','8','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(src)],check=True,timeout=30)
    art=np.zeros((80,60,4),np.uint8);art[4:76,8:52]=[120,160,180,255];raw=cv.imencode('.png',art)[1].tobytes();asset=hashlib.sha256(raw).hexdigest()+'.png';path=tmp_path/asset;path.write_bytes(raw)
    scene={**DEFAULT,'asset':asset,'camera':2,'exposure':1,'frames':8,'x':.45,'end_x':.45,'y':.7,'end_y':.7,'height':.2,'anchor_x':.45,'anchor_y':.7,'track_x':.1,'track_y':.2,'track_w':.7,'track_h':.7}
    assert validate(scene,tmp_path,2.)==scene
    legacy={k:scene[k] for k in V30_FIELDS};legacy['camera']=0
    assert validate(legacy,tmp_path,2.)['exposure']==0
    with pytest.raises(ValueError,match='at most 55%'):validate({**scene,'track_x':0.,'track_y':0.,'track_w':1.,'track_h':1.},tmp_path,2.)
    cfg=dict(mode='participant',asset=str(path),motion=[[0,.45,.7,.2],[7,.45,.7,.2]],depth_anchor=[.45,.7],static_surface=REGION,shadow=.15,light=1,exposure_match=True)
    recipe=dict(fps=30,frames=8,size=[320,180],sources={'base':str(src)},performance=[0,8,'base',0],layers={'base':cfg})
    before=src.read_bytes();r=render_recipe(recipe,out,depth_factory=Depth);assert r['frames']==8 and r['shots'][0]['stationary_surface']['depth_inferences']==4 and r['shots'][0]['depth_audit']['depth_warning_frames']==0
    previous=out.read_bytes();cfg['track_region']=REGION
    with pytest.raises(ValueError,match='cannot use camera tracking'):render_recipe(recipe,out,depth_factory=Depth)
    assert out.read_bytes()==previous and src.read_bytes()==before
    cfg.pop('track_region');cfg['motion']=[[0,.95,.7,.2],[7,.95,.7,.2]]
    with pytest.raises(ValueError,match='outside stationary surface'):render_recipe(recipe,out,depth_factory=Depth)
    assert out.read_bytes()==previous
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(out),'-f','null','-'],check=True,timeout=30)


@pytest.mark.parametrize('exposure',[1,2])
def test_static_surface_api_live_roundtrip(tmp_path,exposure):
    import threading
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from studio_mv_scene_editor import build_router,DEFAULT
    from studio_mv_live_participant import render as live_render
    source=tmp_path/'source.mp4';bg=tmp_path/'bg.png';cv.imwrite(str(bg),frame())
    subprocess.run(['ffmpeg','-v','error','-y','-loop','1','-framerate','30','-i',str(bg),'-frames:v','60','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(source)],check=True,timeout=30)
    jobs={};errors={}
    class Inline:
        def submit(self,f):f()
    def register(*_):
        key=f'{len(jobs)+1:032x}';jobs[key]={};return key
    def fail(j,e,_):jobs[j].update(status='error');errors[j]=str(e)
    def real(recipe,dest,**kw):return render_recipe(recipe,dest,depth_factory=Depth,**kw)
    app=FastAPI();app.include_router(build_router(project_dir=lambda _:tmp_path,read_project=lambda _:{'kind':'clip_source','status':'ready','source_file':'source.mp4'},probe_media=lambda _:{'width':320,'height':180,'duration':2.,'has_video':True,'has_audio':False},register_job=register,executor=Inline(),jobs=jobs,job_lock=threading.Lock(),fail_job=fail,check_cancel=lambda _:None,sanitize_settings=lambda _: {},render_recipe=real))
    c=TestClient(app);u='/api/projects/test/scene-shot';art=np.zeros((80,60,4),np.uint8);art[4:76,8:52]=[120,160,180,255];raw=cv.imencode('.png',art)[1].tobytes()
    a=c.post(u+'/asset',files={'file':('art.png',raw,'image/png')});assert a.status_code==200,a.text
    scene={**DEFAULT,'asset':a.json()['asset'],'camera':2,'exposure':exposure,'frames':8,'x':.45,'end_x':.45,'y':.7,'end_y':.7,'height':.2,'anchor_x':.45,'anchor_y':.7,'track_x':.1,'track_y':.2,'track_w':.7,'track_h':.7}
    s=c.post(u+'/edit',json={'revision':0,'op':'save','scene':scene});assert s.status_code==200,s.text
    assert c.post(u+'/edit',json={'revision':1,'op':'undo'}).json()['scene'] is None
    assert c.post(u+'/edit',json={'revision':2,'op':'redo'}).json()['scene']==scene
    # This is the actual project API normalization/render/export path, not a stub renderer.
    r=c.post(u+'/render',json={'revision':3,'quality':'native'});assert r.status_code==200,r.text
    j=jobs[r.json()['job_id']];assert j['status']=='done',errors
    assert j['outputs']['report']['shots'][0]['stationary_surface']['frames']==8
    key='participant-'+scene['asset'][:-4];layer={'id':'live-test','kind':'participant','at':0,'length':10,'scene':scene,'asset':key}
    out=tmp_path/'live.mp4';before=source.read_bytes();rr=live_render(source,layer,{key:{'path':tmp_path/'participant-shots'/scene['asset']}},out,320,180,depth_factory=Depth)
    assert rr['frames']==10 and rr['shots'][0]['stationary_surface']['frames']==10 and source.read_bytes()==before
    assert ('ambient_relight' in j['outputs']['report']['shots'][0])==(exposure==2)
    assert ('ambient_relight' in rr['shots'][0])==(exposure==2)
    assert c.get(u).json()['scene']==scene
