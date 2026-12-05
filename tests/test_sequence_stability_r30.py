"""Cross-system reliability regressions; actual long-source and output media."""
import json
import subprocess
from pathlib import Path
from threading import Lock

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
import studio_sequence as seq
import studio_sequence_api as api
import studio_sequence_render as renderer
import studio_sequence_quality as quality
import studio_cinematic_captions as captions
import studio_sequence_deep_review as deep_review


def ff(*args):
    return subprocess.check_output(['ffmpeg','-v','error','-nostdin','-y',*map(str,args)],timeout=60)


def test_long_source_seek_and_exact_render(tmp_path):
    source=tmp_path/'source.mp4';long=tmp_path/'long.mp4';out=tmp_path/'edit.mp4'
    ff('-f','lavfi','-i','color=red:s=160x90:r=30:d=3','-f','lavfi','-i','sine=f=440:r=48000:d=3','-c:v','libx264','-threads','1','-c:a','aac',source)
    ff('-f','lavfi','-i','color=black:s=160x90:r=1:d=1805','-vf',"drawbox=x=0:y=0:w=iw:h=ih:color=blue:t=fill:enable='gte(t,1802)'",'-c:v','libx264','-preset','ultrafast','-threads','1',long)
    a={'source':{'path':source,'duration':3.,'has_video':True,'has_audio':True},
       'long':{'path':long,'duration':1805.,'has_video':True,'has_audio':False,'approved_range':(54060,54150)}}
    s=seq.initial(a);offset=1802*30
    overlay=seq.apply(s,{'op':'put','layer':{'id':'clip','kind':'visual','asset':'long','at':30,'length':30,'offset':offset,'fade':0}},a)
    assert overlay['layers'][0]['offset']==offset
    s=seq.apply(s,{'op':'assemble-picture','edits':[{'asset':'long','at':30,'length':30,'offset':offset}]},a)
    assert s['base']['frames']==90 and s['base']['pieces'][1]['start']==offset and s['base']['pieces'][1]['audio_start']==30
    r=renderer.render(s,a,out,width=160,height=90)
    assert r['review']['presentation_clock_verified'] and r['review']['frames']==90
    x=np.frombuffer(ff('-i',out,'-an','-f','rawvideo','-pix_fmt','rgb24','-threads','1','-'),dtype=np.uint8).reshape(90,90,160,3)
    assert x[15,45,80,0]>220 and x[45,45,80,2]>220 and x[75,45,80,0]>220
    original=quality.probe
    def shifted(path,*args):
        result=original(path,*args)
        if 'packet=pts' in args:result['packets'][3]['pts']=int(result['packets'][3]['pts'])+50
        return result
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(quality,'probe',shifted)
        with pytest.raises(RuntimeError,match='presentation clock'):quality.verify(out,90,160,90)


def test_history_budget_reopen_and_missing_media(tmp_path,monkeypatch):
    source=tmp_path/'source.mp4';source.write_bytes(b'source')
    picture=tmp_path/'picture.mp4';picture.write_bytes(b'picture')
    assets={'source':{'path':source,'duration':12.,'has_video':True,'has_audio':False},'picture':{'path':picture,'duration':12.,'has_video':True,'has_audio':False}}
    monkeypatch.setattr(seq,'STORE_LIMIT',4000)
    store=seq.Store(tmp_path,assets);assert store.get()['revision']==0
    for i in range(20):
        view=store.mutate(i,{'op':'put','layer':{'id':'pic','kind':'visual','asset':'picture','at':i,'length':30,'offset':i,'fade':0}})
    assert view['history_limited'] and view['state']['layers'][0]['at']==19 and store.path.stat().st_size<=4000
    reopened=seq.Store(tmp_path,assets);assert reopened.get()==view
    previous=reopened.mutate(20,{'op':'undo'});assert previous['state']['layers'][0]['at']==18
    picture.unlink();assert reopened.get()['media_error']
    reset=reopened.mutate(21,{'op':'reset'});assert not reset['media_error'] and reset['state']['layers']==[]


def test_caption_companion_matches_burn_in():
    words=[{'start':.101,'end':.7,'text':'<Lead>'},{'start':.7,'end':1.2,'text':'& voice'}]
    ass=captions.build(words,60,640,360,'word-highlight');vtt=captions.build_vtt(words,60)
    assert '0:00:00.13,0:00:00.70' in ass
    assert '00:00:00.133 --> 00:00:01.200' in vtt
    assert '&lt;Lead&gt; &amp; voice' in vtt and '<Lead>' not in vtt


def test_api_does_not_publish_failed_review(tmp_path,monkeypatch):
    source=tmp_path/'source.mp4';source.write_bytes(b'source')
    jobs={};job='b'*32
    class Inline:
        def submit(self,f):f()
    def register(*args):
        jobs[job]={};return job
    def fail(j,exc,started):jobs[j].update(status='error',error=str(exc))
    def render(s,a,out,**kw):out.write_bytes(b'rendered');return {}
    def reject(*args,**kw):raise RuntimeError('review rejected')
    monkeypatch.setattr(renderer,'render',render);monkeypatch.setattr(deep_review,'review',reject)
    app=FastAPI();app.include_router(api.build_router(project_dir=lambda p:tmp_path,read_project=lambda p:{'kind':'clip_source','status':'ready','source_file':'source.mp4'},broll_library=lambda:[],brand_asset=lambda k:None,probe_media=lambda p:{'duration':3.,'has_video':True,'has_audio':False},register_job=register,executor=Inline(),jobs=jobs,job_lock=Lock(),fail_job=fail,check_cancel=lambda j:None,sanitize_settings=lambda a:{}))
    client=TestClient(app);url='/api/projects/test/sequence'
    assert client.get(url).json()['revision']==0
    assert client.post(url+'/render',json={'revision':0,'deep_review':True}).status_code==200
    assert jobs[job]['status']=='error' and 'review rejected' in jobs[job]['error']
    assert not list(tmp_path.glob('sequence-'+job+'.*'))
    assert not list(tmp_path.glob('.sequence-export-*'))
    for ext in ('mp4','vtt','ass','json'):
        assert client.get(url+'/output/'+job+'.'+ext).status_code==404


def test_fractional_edit_audio_packet_clock(tmp_path,monkeypatch):
    source=tmp_path/'source.mp4';out=tmp_path/'edit.mp4'
    ff('-f','lavfi','-i','testsrc2=s=160x90:r=30','-frames:v','31','-c:v','libx264','-threads','1','-video_track_timescale','30000',source)
    a={'source':{'path':source,'duration':31/30,'has_video':True,'has_audio':False}}
    r=renderer.render(seq.initial(a),a,out,width=160,height=90)
    assert r['review']['frames']==31 and r['review']['audio_packet_clock_verified']
    assert r['review']['av_delta_ms']==0
    original=quality.probe
    def gap(path,*args):
        result=original(path,*args)
        if 'packet=pts,duration' in args:result['packets'].pop(3)
        return result
    monkeypatch.setattr(quality,'probe',gap)
    with pytest.raises(RuntimeError,match='audio packet coverage'):quality.verify(out,31,160,90)


def test_generated_preview_range_isolated_from_unrelated_media(tmp_path):
    import studio_blender_takes as registry
    source=tmp_path/'source.mp4';source.write_bytes(b'fixture')
    movie=tmp_path/'take.mp4'
    ff('-f','lavfi','-i','testsrc2=s=640x360:r=30:d=0.8','-c:v','libx264','-threads','1','-movflags','+faststart','-video_track_timescale','30000',movie)
    settings={'template':'stage','frames':24,'width':640,'height':360}
    ident=registry.publish(tmp_path,movie,settings,1,[])
    (tmp_path/'sequence-blender'/'blender-ffffffffffffffff').mkdir()
    def forbidden(*args):
        raise AssertionError('Preview must not inspect unrelated media')
    app=FastAPI()
    app.include_router(api.build_router(project_dir=lambda p:tmp_path,
        read_project=lambda p:{'kind':'clip_source','status':'ready','source_file':'source.mp4'},
        broll_library=forbidden,brand_asset=forbidden,probe_media=forbidden,
        register_job=forbidden,executor=None,jobs={},job_lock=Lock(),fail_job=forbidden,
        check_cancel=forbidden,sanitize_settings=lambda a:{}))
    client=TestClient(app);url='/api/projects/test/sequence/blender-media/'
    response=client.get(url+ident,headers={'Range':'bytes=0-127'})
    assert response.status_code==206 and response.content==movie.read_bytes()[:128]
    assert response.headers['content-range'].startswith('bytes 0-127/')
    still=client.get(url+ident+'?poster=true')
    assert still.status_code==200 and still.headers['content-type']=='image/jpeg' and still.content.startswith(b'\xff\xd8')
    assert client.get(url+ident+'?poster=true').content==still.content
    assert client.get(url+'blender-1111111111111111').status_code==404
    registry.asset(tmp_path,ident)['path'].write_bytes(b'corrupt')
    assert client.get(url+ident).status_code==422
