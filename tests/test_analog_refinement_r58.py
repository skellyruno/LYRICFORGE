import copy,io,subprocess
from pathlib import Path
import numpy as np
import pytest
from PIL import Image
import studio_sequence as seq
import studio_sequence_render as renderer
import studio_sequence_quality as quality
from studio_analog_preview import compare,segments
from studio_analog_motion import residual_motion


def ff(*args):return subprocess.check_output(['ffmpeg','-v','error','-nostdin',*map(str,args)],timeout=60)


def fixture(tmp_path):
    path=tmp_path/'source.mp4'
    ff('-f','lavfi','-i','testsrc2=s=320x180:r=30:d=4','-f','lavfi','-i','sine=f=997:r=48000:d=4','-c:v','libx264','-threads','1','-c:a','aac','-video_track_timescale','30000','-movie_timescale','48000',path)
    a={'source':{'path':path,'duration':4.,'has_video':True,'has_audio':True}};return a,seq.initial(a)


def config(kind='mirror-left'):
    return {'strength':.65,'seed':58,'matte':False,'events':[{'kind':kind,'at':30,'length':30 if kind not in ('burn','leader') else 16}]}


def test_normalized_base_reuse_real_composite(tmp_path,monkeypatch):
    a,s=fixture(tmp_path);s['analog_ritual']=config()
    assert quality.normalized_base_source(s,a,320,180)==a['source']['path']
    assert quality.picture_copy_source(s,a,320,180) is None
    def forbidden(*args,**kw):raise AssertionError('Unnecessary intermediate encode')
    monkeypatch.setattr(renderer.tl,'render',forbidden)
    out=tmp_path/'finish.mp4';r=renderer.render(s,a,out,width=320,height=180)
    assert r['base_reused'] and r['encoder']=='libx264' and r['review']['frames']==120 and r['review']['audio_packet_clock_verified']
    assert quality.normalized_base_source(s,a,640,360) is None
    bad=copy.deepcopy(s);bad['base']['pieces'][0]['start']=1
    assert quality.normalized_base_source(bad,a,320,180) is None
    bad=copy.deepcopy(s);bad['base']['pieces'][0]['audio']=None
    assert quality.normalized_base_source(bad,a,320,180) is None


@pytest.mark.parametrize('kind',['mirror-left','mirror-right','diptych','echo','leader','burn'])
def test_actual_optical_preview(tmp_path,kind):
    a,s=fixture(tmp_path);t=config(kind);before=copy.deepcopy(s)
    raw,at=compare(s,a,t,0);im=np.array(Image.open(io.BytesIO(raw))).astype(np.float32)
    assert im.shape==(270,960,3) and s==before and at==30+t['events'][0]['length']//2
    left,right=im[:,:480],im[:,480:]
    assert np.mean(abs(left-right))>2
    if kind.startswith('mirror') or kind=='diptych':assert np.mean(abs(right-right[:,::-1]))<10


def test_preview_cut_and_protected_ranges(tmp_path):
    a,s=fixture(tmp_path)
    s['base']['pieces']=[{'asset':'source','start':0,'length':36,'audio':'source','audio_start':0},{'asset':'source','start':60,'length':84,'audio':'source','audio_start':36}]
    assert segments(s,30,46)==[(30,36,'source',30),(36,46,'source',60)]
    im,at=compare(s,a,config('burn'),0);assert at==38 and im.startswith(b'\xff\xd8')
    s['layers']=[{'id':'title','kind':'title','at':33,'length':30}]
    with pytest.raises(ValueError,match='protected'):compare(s,a,config('burn'),0)


def test_camera_compensation_removes_pan_and_cut_motion():
    import cv2
    rng=np.random.default_rng(58);image=cv2.GaussianBlur(rng.random((34,96),dtype=np.float32),(3,3),.5)
    frames=np.stack([np.roll(image,i*2,axis=1) for i in range(10)])
    motion,valid,count=residual_motion(frames,[],[])
    assert count>=6 and motion.mean()<np.abs(np.diff(frames,axis=0)).mean()*.4
    _,valid,_=residual_motion(frames,[15],[24]);assert not valid[4] and not valid[7]


def test_analog_preview_api_read_only(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from threading import Lock
    import studio_sequence_api as api
    a,s=fixture(tmp_path);app=FastAPI();app.include_router(api.build_router(project_dir=lambda p:tmp_path,read_project=lambda p:{'kind':'clip_source','status':'ready','source_file':'source.mp4'},broll_library=lambda:[],brand_asset=lambda k:None,probe_media=lambda p:{'duration':4.,'has_video':True,'has_audio':True},register_job=lambda *a:'unused',executor=None,jobs={},job_lock=Lock(),fail_job=lambda *a:None,check_cancel=lambda *a:None,sanitize_settings=lambda a:{}))
    client=TestClient(app);url='/api/projects/test/sequence';client.get(url)
    r=client.post(url+'/analog-preview',json={'revision':0,'treatment':config(),'index':0});assert r.status_code==200,r.text
    assert r.json()['image'].startswith('data:image/jpeg;base64,') and client.get(url).json()['revision']==0
    assert client.post(url+'/analog-preview',json={'revision':1,'treatment':config(),'index':0}).status_code==409


def test_dense_preexisting_optical_passage_is_not_amplified():
    import studio_analog_ritual as analog
    state={'base':{'frames':1800},'layers':[],'transitions':[]}
    analysis={'cuts':[30,60,90,120,150,180,210,240,600,900,1200], 'flashes':[45,105,165,225],'mirrors':[],'motion_windows':[]}
    r=analog.propose(state,analysis,outro=180)
    events=r['treatment']['events'];assert events
    assert not any(e['kind'] in ('leader','burn') and e['at']<240 for e in events)
