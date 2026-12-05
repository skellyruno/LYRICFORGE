import copy
import io
import json
import subprocess
from pathlib import Path
import numpy as np
import pytest
from PIL import Image
import studio_analog_ritual as ar
import studio_analog_direction as direction
import studio_sequence as seq
import studio_sequence_render as renderer
import studio_cinematic_layers as cine


def ff(*args):return subprocess.check_output(['ffmpeg','-v','error','-nostdin',*map(str,args)],timeout=60)


def test_visual_rhythm_flash_cut_and_motion():
    x=np.zeros((40,54,96,3),np.uint8);x[:,:,:48]=[30,80,40];x[:,:,48:]=[60,30,90]
    x[10]=220;x[20:]=[160,180,90]
    r=ar.analyze_samples(x)
    assert 30 in r['flashes'] and 60 in r['cuts'] and 30 not in r['cuts']
    assert r['samples']==40
    a=np.zeros((20,54,96,3),np.uint8);a[:,:,20:76]=120
    assert ar.analyze_samples(a)['mirrors']==[[0,60]]


def test_profile_bounds_density_and_protected():
    s={'base':{'frames':1800},'layers':[{'id':'title','kind':'title','at':0,'length':90}], 'transitions':[]}
    a={'cuts':[90,300,600,900,1200,1500], 'flashes':[300],'mirrors':[[400,500]],'anchors':[[950,.28]]}
    r=ar.propose(s,a,outro=300,beats=[90,600]);t=r['treatment'];ev=t['events']
    assert r==ar.propose(s,a,outro=300,beats=[90,600]) and r['beat_near_cuts']==2
    assert ev and all(e['at']>=90 and e['at']+e['length']<=1500 for e in ev)
    assert all(not (e['kind'] in ('leader','burn') and abs(e['at']+8-300)<24) for e in ev)
    assert ar.validate(t,1800)==t and sum(e['length'] for e in ev)<=600
    for bad in ([{'kind':'burn','at':0,'length':16},{'kind':'leader','at':40,'length':16}], [{'kind':'mirror-left','at':0,'length':40,'anchor':.9}], [{'kind':'eq','at':0,'length':24}]):
        with pytest.raises(ValueError):ar.validate({**t,'events':bad},1800)


def test_actual_render_and_recall(tmp_path):
    source=tmp_path/'source.mp4';target=tmp_path/'finish.mp4'
    ff('-f','lavfi','-i','testsrc2=s=320x180:r=30:d=18','-f','lavfi','-i','sine=f=440:r=48000:d=18','-c:v','libx264','-threads','1','-c:a','aac',source)
    assets={'source':{'path':source,'duration':18.,'has_video':True,'has_audio':True}}
    old=seq.initial(assets);state=seq.Store(tmp_path,assets)
    config={'strength':.75,'seed':13,'matte':True,'events':[{'kind':'mirror-left','at':30,'length':30,'anchor':.5},{'kind':'echo','at':100,'length':30},{'kind':'leader','at':180,'length':16},{'kind':'mirror-right','at':240,'length':30,'anchor':.25},{'kind':'burn','at':440,'length':16}]}
    state.mutate(0,{'op':'analog-ritual','treatment':config});saved=state.snapshot(1)
    assert saved['analog_ritual']==config and saved['base']==old['base']
    with pytest.raises(ValueError,match='Remove Analog'):state.mutate(1,{'op':'ripple','instruction':'cut 0 to 1'})
    state.mutate(1,{'op':'undo'});assert state.snapshot(2)==old
    state.mutate(2,{'op':'redo'});assert state.snapshot(3)==saved
    r=renderer.render(saved,assets,target,width=320,height=180)
    assert r['review']['frames']==540 and r['review']['audio_packet_clock_verified'] and r['review']['av_delta_ms']==0
    assert r['analog_ritual']['applied_events']==config['events'] and r['analog_ritual']['matte_pixels']==34
    def pic(path,t):
        return np.frombuffer(ff('-ss',str(t),'-i',path,'-frames:v','1','-vf','scale=320:180','-pix_fmt','rgb24','-threads','1','-f','rawvideo','-'),np.uint8).reshape(180,320,3).astype(np.float32)
    a=pic(target,1.5);b=pic(source,1.5)
    assert a[:30].max()<20
    assert np.mean(abs(a[40:140]-a[40:140,::-1]))<np.mean(abs(b[40:140]-b[40:140,::-1]))*.25
    assert np.mean(abs(pic(target,6.25)-pic(target,5.5)))>4
    state.mutate(3,{'op':'analog-ritual','treatment':None});assert state.snapshot(4)==old
    if __import__('os').environ.get('SCENE_PROOF_DIR'):
        import shutil,os
        proof=Path(os.environ['SCENE_PROOF_DIR']);proof.mkdir(parents=True,exist_ok=True);shutil.copyfile(target,proof/'r56-analog-ritual-fixture.mp4')


def test_title_branding_and_reference_roles(tmp_path):
    title={'text':'SKELL MOTION','x':.5,'y':.5,'size':.08,'color':'ivory','style':'editorial'}
    p=tmp_path/'title.png';r=cine.title_plate(title,640,360,p);assert Image.open(p).getbbox() and r['bounds'][2]<=640*.92
    assert direction.environment_match({'keywords':['forest foliage']}) and not direction.environment_match({'keywords':['studio performance']})
    from test_generation_campaign_r35 import fixture
    from studio_generation_campaign import plan
    args=fixture();q=plan(*args,direction='Original film',creative_profile='analog_ritual')
    assert q['creative_profile']=='analog_ritual' and 'extremely wide' in q['jobs'][0]['prompt']
    assert q['jobs'][-1]['creative_role']=='resolve'
    report={'branding_windows':[{'role':'opening','at':0,'length':60},{'role':'closing','at':540,'length':60}]}
    s={'layers':[{'id':'title','kind':'title','at':0,'length':60}],'transitions':[]}
    placements=direction.branding(s,{'logo':{'has_video':True,'emblem_take':{'settings':{'frames':60}}}},report,'logo')
    assert len(placements)==1 and placements[0]['layer']['id']=='ritual-emblem-closing'
    assert direction.branding(s,{},report,'')==[]


def test_real_review_api(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from threading import Lock
    import studio_sequence_api as api
    source=tmp_path/'source.mp4';ff('-f','lavfi','-i','testsrc2=s=320x180:r=30:d=8','-c:v','libx264','-threads','1',source)
    app=FastAPI();app.include_router(api.build_router(project_dir=lambda p:tmp_path,read_project=lambda p:{'kind':'clip_source','status':'ready','source_file':'source.mp4'},broll_library=lambda:[],brand_asset=lambda k:None,probe_media=lambda p:{'duration':8.,'has_video':True,'has_audio':False},register_job=lambda *a:'unused',executor=None,jobs={},job_lock=Lock(),fail_job=lambda *a:None,check_cancel=lambda *a:None,sanitize_settings=lambda a:{}))
    client=TestClient(app);url='/api/projects/test/sequence';assert client.get(url).json()['revision']==0
    r=client.post(url+'/analog-review',json={'revision':0,'outro':60});assert r.status_code==200,r.text
    report=r.json();assert report['visual']['samples']==80 and report['outro_frames']==60
    assert client.get(url).json()['revision']==0
    r=client.post(url+'/edit',json={'revision':0,'action':report['action']});assert r.status_code==200,r.text
    assert r.json()['state']['analog_ritual']==report['treatment']
    assert client.post(url+'/analog-review',json={'revision':0}).status_code==409


def test_exact_intermediate_multiple_fractional_cuts(tmp_path):
    import studio_timeline as tl
    import studio_sequence_quality as quality
    source=tmp_path/'source.mp4';target=tmp_path/'base.mp4'
    ff('-f','lavfi','-i','testsrc2=s=160x90:r=30:d=3','-f','lavfi','-i','sine=f=440:r=48000:d=3','-c:v','libx264','-threads','1','-c:a','aac',source)
    a={'source':{'path':source,'duration':3.,'has_video':True,'has_audio':True}}
    pieces=[{'asset':'source','start':start,'length':length,'audio':'source','audio_start':start} for start,length in [(0,13),(20,19),(40,19)]]
    tl.render({'fps':30,'frames':51,'pieces':pieces},a,target,width=160,height=90)
    r=quality.verify(target,51,160,90);assert r['audio_packet_clock_verified'] and r['presentation_clock_verified']


def test_protected_title_unchanged_and_matte_suppressed(tmp_path):
    source=tmp_path/'source.mp4';target=tmp_path/'finish.mp4'
    ff('-f','lavfi','-i','testsrc2=s=320x180:r=30:d=4','-c:v','libx264','-threads','1',source)
    assets={'source':{'path':source,'duration':4.,'has_video':True,'has_audio':False}}
    state=seq.apply(seq.initial(assets),{'op':'put','layer':{'id':'title','kind':'title','at':20,'length':30,'title':{'text':'RITUAL','x':.5,'y':.85,'size':.08,'color':'ivory','style':'editorial'}}},assets)
    state=seq.apply(state,{'op':'analog-ritual','treatment':{'strength':.8,'seed':13,'matte':True,'events':[{'kind':'mirror-left','at':22,'length':24}]}},assets)
    report=renderer.render(state,assets,target,width=320,height=180)['analog_ritual']
    assert report['protected_events']==1 and report['applied_events']==[] and report['matte_suppressed']
    im=np.frombuffer(ff('-ss','1','-i',target,'-frames:v','1','-pix_fmt','rgb24','-threads','1','-f','rawvideo','-'),np.uint8).reshape(180,320,3)
    assert np.mean(im[-25:])>20
