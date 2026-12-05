"""Real editor + FFmpeg stem switching and native styled captions."""
import json
import os
import socket
import subprocess
import threading
import time
import uuid
import wave
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright, expect
import uvicorn
import studio_sequence_api as api


def probe(path):
    data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    return {'duration':float(data['format']['duration']),'has_video':any(s['codec_type']=='video' for s in data['streams']),'has_audio':any(s['codec_type']=='audio' for s in data['streams'])}


def test_multicamera_caption_workflow(tmp_path):
    n=8*16000;t=np.arange(n)/16000;beat=np.zeros(n)
    for i in range(16):
        p=i*8000;u=np.arange(1600)/16000;beat[p:p+1600]=.5*np.sin(2*np.pi*80*u)*np.exp(-45*u)
    a=.22*np.sin(2*np.pi*400*t)*(t<4);b=.09*np.sin(2*np.pi*1200*t)*(t>=4)
    broll=[]
    for key,x in [('mix',beat+a+b),('vox',a),('instrument',b)]:
        path=tmp_path/(key+'.wav')
        with wave.open(str(path),'wb') as w:
            w.setparams((1,2,16000,len(x),'NONE','not compressed'));w.writeframes((x*32767).astype('<i2').tobytes())
        broll.append({'name':key,'path':path,'keywords':['soundtrack']})
    for key,color in [('source','black'),('camera-a','red'),('camera-b','blue')]:
        path=tmp_path/(key+'.mp4')
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'color={color}:s=320x180:r=30:d=8','-c:v','libx264','-threads','1',str(path)],check=True)
        if key!='source':broll.append({'name':key,'path':path,'keywords':[]})
    source=tmp_path/'source.mp4'
    project={'kind':'clip_source','status':'ready','source_file':'source.mp4','title':'Multicamera QA','clip_suggestions':[{'start':0.,'end':8.,'score':.9,'title':'Stem QA','reasons':['Local fixture']}]}
    app=FastAPI();jobs={};lock=threading.Lock();executor=ThreadPoolExecutor(max_workers=1)
    def register(*args):
        job=uuid.uuid4().hex
        with lock:jobs[job]={'id':job,'status':'rendering','stage':'preparing','progress':0}
        return job
    def check_cancel(job):
        with lock:
            if jobs[job].get('cancel'):raise RuntimeError('Cancelled')
    def failed(job,exc,started):
        with lock:jobs[job].update(status='error',stage='error',error=str(exc))
    # Recognition contract fixture, not a trained model. The provider still
    # receives real decoded, source-offset audio through the production job.
    def recognize_audio(path,duration,cancel):
        cancel()
        with wave.open(str(path),'rb') as f:assert f.getframerate()==16000 and f.getnframes()==8*16000
        assert duration==8.
        return [{'words':[{'text':text,'start':start,'end':start+1.,'probability':.93} for text,start in [('Voice',1.),('first',2.)]]},{'words':[{'text':text,'start':start,'end':start+1.,'probability':.9} for text,start in [('Music',5.),('next',6.)]]}]
    app.include_router(api.build_router(project_dir=lambda pid:tmp_path,read_project=lambda pid:project,broll_library=lambda:broll,brand_asset=lambda k:None,probe_media=probe,register_job=register,executor=executor,jobs=jobs,job_lock=lock,fail_job=failed,check_cancel=check_cancel,sanitize_settings=lambda a:{},recognize_audio=recognize_audio))
    @app.get('/api/projects/test')
    def info():return project
    @app.get('/api/projects/test/source')
    def original():return FileResponse(source,media_type='video/mp4')
    @app.get('/api/clips/capabilities')
    def caps():return {}
    @app.get('/api/jobs/{job}')
    def get_job(job:str):
        with lock:
            if job not in jobs:raise HTTPException(404)
            return dict(jobs[job])
    app.mount('/static',StaticFiles(directory='static'),name='static')
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(app,log_level='warning'))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started
        proof=Path(os.getenv('SCENE_PROOF_DIR','scene-proof'));proof.mkdir(parents=True,exist_ok=True)
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,args=['--use-angle=swiftshader','--enable-unsafe-swiftshader'])
            page=browser.new_page(viewport={'width':1280,'height':900});page.set_default_timeout(30000)
            url=f'http://127.0.0.1:{port}';endpoint=url+'/api/projects/test/sequence'
            page.goto(url+'/static/index.html?desktop=1',wait_until='domcontentloaded')
            page.wait_for_function('typeof window.SkellyClips?.open === "function"')
            page.evaluate("window.SkellyClips.open('test')")
            page.locator('#clipReadyStep').wait_for(state='visible')
            page.locator('#sequencePanel > summary').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 0')
            result=page.request.post(endpoint+'/edit',data={'revision':0,'action':{'op':'put','layer':{'id':'score','kind':'music','asset':'mix','at':0,'length':240,'offset':0,'gain':1,'duck':False}}})
            assert result.ok,result.text()
            before=result.json()['state']
            page.locator('#seqRefresh').click();expect(page.locator('#seqStatus')).to_contain_text('revision 1')
            page.locator('#seqVocalPanel > summary').click()
            page.locator('#seqVocalLayer').select_option('score')
            page.locator('#seqVocalLyrics').fill('Voice first\nMusic next')
            page.locator('#seqVocalRun').click()
            expect(page.locator('#seqVocalStatus')).to_contain_text('Matched authored lyrics',timeout=60000)
            page.locator('#seqVocalCaptions').click()
            assert len(json.loads(page.locator('#seqCaptionWords').input_value()))==4
            page.locator('#seqVocalPlan').click()
            expect(page.locator('#seqPlanUseVocal')).to_be_checked()
            page.locator('#seqPlanReview').click()
            expect(page.locator('#seqPlanResult')).to_contain_text('2 imported lyric lines',timeout=60000)
            assert page.request.get(endpoint).json()['revision']==1
            for width,name in [(1280,'wide'),(860,'compact')]:
                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                page.locator('#seqVocalPanel').screenshot(path=str(proof/f'r31-vocal-contract-{name}.png'))
                assert page.locator('#seqVocalPanel').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.locator('#seqCuePanel').evaluate('(e)=>e.open=false')
            page.locator('#seqVocalPanel').evaluate('(e)=>e.open=false')
            page.locator('#seqStemPanel > summary').click()
            page.locator('#seqStemMix').select_option('score')
            page.locator('#seqStemBeats').fill('2')
            for i,(stem,cam) in enumerate([('vox','camera-a'),('instrument','camera-b')]):
                row=page.locator('#seqStemPairs .stem-pair').nth(i)
                row.locator('.stem-audio').select_option(stem)
                row.locator('.stem-camera').select_option(cam)
            page.locator('#seqStemReview').click()
            expect(page.locator('#seqStemResult')).to_contain_text('synchronized shots',timeout=30000)
            expect(page.locator('#seqStemResult')).to_contain_text('camera-a')
            expect(page.locator('#seqStemResult')).to_contain_text('camera-b')
            assert page.request.get(endpoint).json()['revision']==1
            for width,name in [(1280,'wide'),(860,'compact')]:
                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                page.locator('#seqStemPanel').evaluate("(e)=>e.scrollIntoView({block:'center'})")
                page.locator('#seqStemPanel').screenshot(path=str(proof/f'r25-stem-panel-{name}.png'))
                assert page.locator('#seqStemPanel').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.locator('#seqStemApply').click();expect(page.locator('#seqStatus')).to_contain_text('revision 2')
            after=page.request.get(endpoint).json()['state']
            assert after['layers']==before['layers'] and after['base']['frames']==240
            assert [x['asset'] for x in after['base']['pieces']]==['camera-a','camera-b']
            assert page.locator('#seqCaptionWords').input_value()==''
            page.locator('#seqBasePreviewPanel').evaluate('(e)=>e.open=true')
            page.locator('#seqPreviewAt').evaluate("(e)=>{e.value='165';e.dispatchEvent(new Event('input',{bubbles:true}))}")
            page.locator('#seqPreviewLoad').click()
            expect(page.locator('#seqPreviewStatus')).to_contain_text('camera-b')
            page.wait_for_function("document.querySelector('#seqPreviewImage').naturalWidth>0")
            page.locator('#seqBasePreviewPanel').screenshot(path=str(proof/'r31-base-preview.png'))
            page.locator('#seqCaptionStyle').locator('xpath=ancestor::details[1]').evaluate('(e)=>e.open=true')
            page.locator('#seqCaptionStyle').select_option('word-highlight')
            words=[{'start':1.,'end':2.,'text':'Voice'},{'start':2.,'end':3.,'text':'first'},{'start':5.,'end':6.,'text':'Music'},{'start':6.,'end':7.,'text':'next'}]
            page.locator('#seqCaptionWords').fill(json.dumps(words))
            page.locator('#seqEncoder').select_option('cpu')
            page.locator('#seqRender').click()
            expect(page.locator('#seqOutput').get_by_text('Download styled ASS')).to_be_visible(timeout=120000)
            expect(page.locator('#seqOutput')).to_contain_text('packet clock verified')
            page.wait_for_function("document.querySelector('#seqOutput video')?.readyState>=2")
            page.locator('#seqOutput video').evaluate("(v)=>{v.currentTime=1.5}")
            page.wait_for_function("(()=>{const v=document.querySelector('#seqOutput video');return v.readyState>=2&&!v.seeking&&Math.abs(v.currentTime-1.5)<.05})()")
            for width,name in [(1280,'wide'),(860,'compact')]:
                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                page.locator('#seqOutput').screenshot(path=str(proof/f'r31-export-review-{name}.png'))
                assert page.locator('#seqOutput').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            movie=page.request.get(url+page.locator('#seqOutput').get_by_text('Download sequence').get_attribute('href'))
            assert movie.ok;dest=proof/'r25-stem-caption-edit.mp4';dest.write_bytes(movie.body())
            ass=page.request.get(url+page.locator('#seqOutput').get_by_text('Download styled ASS').get_attribute('href'))
            assert ass.ok and ass.text().count('Dialogue:')==4
            (proof/'r25-captions.ass').write_text(ass.text(),encoding='utf-8')
            meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(dest)]))
            assert any(s['codec_type']=='video' and int(s['nb_frames'])==240 for s in meta['streams'])
            assert any(s['codec_type']=='audio' and abs(float(s['duration'])-8)<.05 for s in meta['streams'])
            def picture(t):
                return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-ss',str(t),'-i',str(dest),'-frames:v','1','-vf','scale=320:180','-f','rawvideo','-pix_fmt','rgb24','-threads','1','-']),np.uint8).reshape(180,320,3)
            x=picture(1.5);y=picture(5.5)
            assert x[:90,:,0].mean()>200 and x[:90,:,2].mean()<30
            assert y[:90,:,2].mean()>200 and y[:90,:,0].mean()<30
            assert np.abs(picture(1.5).astype(float)-picture(2.5)).sum()>1000
            audio=np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',str(dest),'-vn','-ac','1','-ar','16000','-f','f32le','-']),dtype='<f4')
            mix=beat+a+b
            assert len(audio)>=len(mix) and np.corrcoef(audio[:len(mix)],mix)[0,1]>.98
            # The existing real stem-directed edit becomes original-media XML.
            page.locator('#seqInterchangePanel > summary').click()
            page.locator('#seqNleReview').click()
            expect(page.locator('#seqNleStatus')).to_contain_text('3 editable clips')
            expect(page.locator('#seqNleXml')).to_be_enabled()
            expect(page.locator('#seqNleReport')).to_be_enabled()
            page.locator('#seqInterchangePanel').screenshot(path=str(proof/'r26-interchange-compact.png'))
            page.set_viewport_size({'width':1280,'height':900})
            page.locator('#seqInterchangePanel').screenshot(path=str(proof/'r26-interchange-wide.png'))
            result=page.request.post(endpoint+'/interchange',data={'revision':2,'format':'720p'})
            assert result.ok,result.text()
            handoff=result.json();xml=ET.fromstring(handoff['xml'])
            assert xml.findtext('sequence/duration')=='240'
            assert [c.findtext('name') for c in xml.findall('./sequence/media/video/track/clipitem')]==['camera-a','camera-b']
            assert xml.findtext('./sequence/media/audio/track[2]/clipitem/name')=='mix'
            assert [int(c.findtext('in')) for c in xml.findall('./sequence/media/video/track/clipitem')]==[0,after['base']['pieces'][0]['length']]
            (proof/'r26-rough-cut.xml').write_text(handoff['xml'],encoding='utf-8')
            (proof/'r26-conform-report.json').write_text(json.dumps(handoff['report'],indent=2),encoding='utf-8')
            page.locator('#seqUndo').click();expect(page.locator('#seqStatus')).to_contain_text('revision 3')
            expect(page.locator('#seqNleXml')).to_be_disabled()
            assert page.request.get(endpoint).json()['state']==before
            # Actual Blender runtime, no fake generated assets or provider mock.
            exe=os.environ.get('SKELL_TEST_BLENDER')
            if exe:
                template_dir=tmp_path/'blender-templates';template_dir.mkdir()
                template=template_dir/'performance.blend'
                setup=Path('tests/blender_stage_fixture_r53.py').resolve()
                subprocess.run([exe,'--background','--factory-startup','-t','2','--python-exit-code','1','--python',str(setup),'--',str(template)],check=True,timeout=90,stdout=subprocess.DEVNULL)
                old_env={k:os.environ.get(k) for k in ('SKELL_BLENDER','SKELL_BLENDER_TEMPLATES')}
                os.environ.update(SKELL_BLENDER=exe,SKELL_BLENDER_TEMPLATES=str(template_dir))
                try:
                    plan={'op':'save_plan','layer':'score','style':'performance','shots':[{'start':0,'end':24,'framing':'wide','motion':'flow'},{'start':24,'end':240,'framing':'wide','motion':'flow'}]}
                    for rev,command in enumerate([plan,{'op':'reference','id':'lead','name':'Lead reference','kind':'character','asset':'camera-a','frame':0},{'op':'assign','shot':1,'references':['lead']}]):
                        r=page.request.post(endpoint+'/production-board',data={'revision':3,'board_revision':rev,'command':command})
                        assert r.ok,r.text()
                    page.locator('#seqRefresh').click();expect(page.locator('#seqStatus')).to_contain_text('revision 3')
                    page.locator('#seqBoardPanel > summary').click();page.locator('#seqBoardLoad').click()
                    expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 3')
                    page.locator('#seqBoardShotsTab').click()
                    page.locator('#seqBlenderPanel > summary').click()
                    page.locator('#seqBlenderTemplate').select_option('performance')
                    expect(page.locator('#seqBlenderGenerate')).to_be_enabled()
                    page.locator('#seqBlenderGenerate').click()
                    expect(page.locator('#seqBlenderStatus')).to_contain_text('Take registered',timeout=180000)
                    saved=page.request.get(endpoint+'/production-board').json()
                    take=saved['board']['shots'][0]['takes'][0]
                    assert saved['board']['revision']==4 and take['asset'].startswith('blender-')
                    assert page.request.get(endpoint).json()['revision']==3
                    movie=page.request.get(endpoint+'/blender-media/'+take['asset'])
                    assert movie.ok
                    dest=proof/'r26-blender-board-take.mp4';dest.write_bytes(movie.body())
                    meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(dest)]))
                    assert len(meta['streams'])==1 and int(meta['streams'][0]['nb_frames'])==24
                    page.wait_for_function("(()=>{const v=document.querySelector('#seqBlenderVideo');return v.readyState>=2&&Number.isFinite(v.duration)&&v.duration>.75})()")
                    page.locator('#seqBlenderVideo').evaluate("v=>{v.pause();v.currentTime=.4}")
                    page.wait_for_function("(()=>{const v=document.querySelector('#seqBlenderVideo');return !v.seeking&&v.readyState>=2&&Math.abs(v.currentTime-.4)<.05})()")
                    # Native Chromium controls can paint a spinner on headless capture.
                    # Wait for a presented decoded frame before capturing.
                    page.locator('#seqBlenderVideo').evaluate("v=>new Promise(resolve=>{if(v.requestVideoFrameCallback){let done=false;const finish=()=>{if(!done){done=true;resolve(true)}};v.requestVideoFrameCallback(finish);setTimeout(finish,500)}else resolve(true)})")
                    assert take['quality'] is not None,take
                    geometry=page.locator('#seqBlenderVideo').evaluate('v=>({aspect:v.clientWidth/v.clientHeight,duration:v.duration})')
                    assert abs(geometry['aspect']-16/9)<.07 and .75<geometry['duration']<.85,geometry
                    page.locator('#seqBlenderPanel').screenshot(path=str(proof/'r26-blender-provider-wide.png'))
                    page.set_viewport_size({'width':860,'height':720})
                    geometry=page.locator('#seqBlenderVideo').evaluate('v=>v.clientWidth/v.clientHeight')
                    assert abs(geometry-16/9)<.07
                    page.locator('#seqBlenderPanel').screenshot(path=str(proof/'r26-blender-provider-compact.png'))
                    # HTTP contract fixture, not a neural generation runtime. Exercise
                    # the actual production API, registry, reference decode and editor.
                    import importlib.util
                    spec=importlib.util.spec_from_file_location('comfy_contract_fixture',Path('tests/test_comfy_takes_r29.py').resolve())
                    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
                    fixture_root=tmp_path/'comfy-fixture';fixture_root.mkdir()
                    encoded,_=fixture.media(fixture_root)
                    png=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss','0.000000000','-i',str(tmp_path/'camera-a.mp4'),'-frames:v','1','-an','-vf','scale=384:216:force_original_aspect_ratio=decrease','-threads','1','-f','image2pipe','-vcodec','png','-'],timeout=15)
                    with fixture.fixture_server(encoded,png) as (port,log,prompt_id):
                        folder=fixture_root/'workflows';folder.mkdir()
                        (folder/'performance.json').write_text(json.dumps(fixture.template()),encoding='utf-8')
                        env={k:os.environ.get(k) for k in ('SKELL_COMFY_PORT','SKELL_COMFY_WORKFLOWS')}
                        os.environ.update(SKELL_COMFY_PORT=str(port),SKELL_COMFY_WORKFLOWS=str(folder))
                        try:
                            page.locator('#seqRefresh').click();expect(page.locator('#seqStatus')).to_contain_text('revision 3')
                            page.locator('#seqBoardLoad').click();expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 4')
                            page.locator('#seqBoardShotsTab').click()
                            page.locator('#seqComfyPanel > summary').click()
                            page.locator('#seqComfyTemplate').select_option('performance')
                            page.locator('#seqComfyPrompt').fill('Restrained performance portrait')
                            page.locator('#seqComfySeed').fill('29')
                            expect(page.locator('#seqComfyRefs')).to_contain_text('Lead reference')
                            page.locator('#seqComfyPreflight').click()
                            expect(page.locator('#seqComfyStatus')).to_contain_text('Runtime node metadata compatible',timeout=20000)
                            for width,name in [(1280,'wide'),(860,'compact')]:
                                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                                panel=page.locator('#seqComfyPanel')
                                assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
                                panel.screenshot(path=str(proof/f'r40-runtime-check-{name}.png'))
                            page.locator('#seqComfyGenerate').click()
                            expect(page.locator('#seqComfyStatus')).to_contain_text('Take registered',timeout=90000)
                            registered=page.request.get(endpoint+'/production-board').json()['board']
                            assert registered['revision']==5 and registered['shots'][0]['selected'] is None
                            new=registered['shots'][0]['takes'][-1]
                            assert new['asset'].startswith('comfy-') and new['length']==24
                            assert page.request.get(endpoint).json()['revision']==3
                            direction=page.request.get(endpoint+'/production-board').json()['review']['direction']
                            assert direction['shots'][0]['shot']==1 and direction['shots'][0]['character']
                            expect(page.locator('#seqBoardStatus')).to_contain_text('Direction:')
                            expect(page.locator('#seqBoardTakes')).to_contain_text('Advisory only; identity not verified.')
                            assert direction['optimization']['optimal'] is True
                            expect(page.locator('#seqBoardStatus')).to_contain_text('Objective proven')
                            for width,name in [(1280,'wide'),(860,'compact')]:
                                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                                evidence=page.locator('#seqBoardTakes .board-direction-evidence')
                                assert evidence.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
                                evidence.screenshot(path=str(proof/f'r34-direction-{name}.png'))
                            page.locator('#seqComparePanel > summary').click()
                            page.locator('#seqCompareRun').click()
                            expect(page.locator('#seqCompareStatus')).to_contain_text('2 takes',timeout=60000)
                            page.wait_for_function("document.querySelector('#seqCompareImage').naturalWidth>0")
                            for width,name in [(1280,'wide'),(860,'compact')]:
                                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                                geometry=page.locator('#seqCompareImage').evaluate('(e)=>({w:e.clientWidth,h:e.clientHeight,nw:e.naturalWidth,nh:e.naturalHeight,available:e.parentElement.clientWidth})')
                                assert geometry['w']>=min(geometry['available']-32,geometry['nw'])-4
                                assert abs(geometry['w']/geometry['h']-geometry['nw']/geometry['nh'])<.02,geometry
                                page.locator('#seqComparePanel').screenshot(path=str(proof/f'r32-take-comparison-{name}.png'))
                                assert page.locator('#seqComparePanel').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
                            assert page.request.get(endpoint+'/production-board').json()['board']==registered
                            assert log[1][1]['prompt']['1']['inputs']['seed']==29
                            assert 'Lead reference' in log[1][1]['prompt']['1']['inputs']['text']
                            media=page.request.get(endpoint+'/comfy-media/'+new['asset']);assert media.ok
                            dest=proof/'r29-comfy-contract-fixture.mp4';dest.write_bytes(media.body())
                            metadata=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(dest)]))
                            assert len(metadata['streams'])==1 and int(metadata['streams'][0]['nb_frames'])==24
                            page.wait_for_function("document.querySelector('#seqComfyVideo').videoWidth>0")
                            for width,name in [(1280,'wide'),(860,'compact')]:
                                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                                page.locator('#seqComfyPanel').screenshot(path=str(proof/f'r29-comfy-contract-{name}.png'))
                                assert page.locator('#seqComfyPanel').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
                            # New R35 campaign: two real HTTP-conformed takes, not neural inference.
                            # Archive the earlier audition board instead of destroying its choices.
                            timeline_before=page.request.get(endpoint).json()['state']
                            commands=[
                                {'op':'archive'},
                                {'op':'save_plan','layer':'score','style':'performance','shots':[
                                    {'start':0,'end':24,'framing':'wide','motion':'flow'},
                                    {'start':24,'end':48,'framing':'medium','motion':'accent'},
                                    {'start':48,'end':240,'framing':'wide','motion':'flow'}]},
                                {'op':'reference','id':'lead','name':'Lead reference','kind':'character','asset':'camera-a','frame':0},
                                {'op':'assign','shot':1,'references':['lead']},
                                {'op':'assign','shot':2,'references':['lead']}]
                            rev=registered['revision']
                            for command in commands:
                                response=page.request.post(endpoint+'/production-board',data={'revision':3,'board_revision':rev,'command':command})
                                assert response.ok,response.text()
                                rev=response.json()['board']['revision']
                            config={'revision':3,'board_revision':rev,'direction':'Slow camera and restrained performance','seed':35,'limit':2}
                            preview=page.request.post(endpoint+'/generation-campaign',data=config)
                            assert preview.ok,preview.text()
                            queued=preview.json()
                            assert [x['shot'] for x in queued['jobs']]==[1,2] and queued['frames']==48,queued
                            stale=page.request.post(endpoint+'/generation-campaign',data={**config,'plan_id':'0'*64})
                            assert stale.status==409,stale.text()
                            page.locator('#seqBoardLoad').click()
                            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision '+str(rev))
                            page.locator('#seqCampaignPanel > summary').click()
                            page.locator('#seqCampaignDirection').fill(config['direction'])
                            page.locator('#seqCampaignSeed').fill('35')
                            page.locator('#seqCampaignLimit').select_option('2')
                            # Reference-first horror must never silently invent a missing location.
                            # Preview before generation; these shots are genuinely unresolved.
                            before_horror=page.request.get(endpoint+'/production-board').json()['board']
                            page.locator('#seqCampaignProfile').select_option('rural_horror')
                            page.locator('#seqCampaignReview').click()
                            expect(page.locator('#seqCampaignStatus')).to_contain_text('0 queued')
                            expect(page.locator('#seqCampaignJobs')).to_contain_text('Assign reference kinds: location')
                            expect(page.locator('#seqCampaignRun')).to_be_disabled()
                            assert page.request.get(endpoint+'/production-board').json()['board']==before_horror
                            for width,name in [(1280,'wide'),(860,'compact')]:
                                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                                panel=page.locator('#seqCampaignPanel')
                                assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
                                panel.screenshot(path=str(proof/f'r46-horror-{name}.png'))
                            page.locator('#seqCampaignProfile').select_option('standard')
                            page.locator('#seqCampaignReview').click()
                            expect(page.locator('#seqCampaignStatus')).to_contain_text('2 queued')
                            expect(page.locator('#seqCampaignRun')).to_be_enabled()
                            for width,name in [(1280,'wide'),(860,'compact')]:
                                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                                panel=page.locator('#seqCampaignPanel')
                                assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
                                panel.screenshot(path=str(proof/f'r35-generation-campaign-{name}.png'))
                            count_before=len(log)
                            page.locator('#seqCampaignRun').click()
                            expect(page.locator('#seqCampaignStatus')).to_contain_text('2 completed',timeout=120000)
                            after_campaign=page.request.get(endpoint+'/production-board').json()['board']
                            assert after_campaign['revision']==rev+2
                            for shot in after_campaign['shots'][:2]:
                                assert shot['selected'] is None and len(shot['takes'])==1
                                assert shot['takes'][0]['asset'].startswith('comfy-') and shot['takes'][0]['length']==24
                            assert page.request.get(endpoint).json()['state']==timeline_before
                            prompts=[x[1]['prompt']['1']['inputs'] for x in log[count_before:] if x[0]=='prompt']
                            assert len(prompts)==2 and [p['seed'] for p in prompts]==[x['seed'] for x in queued['jobs']]
                            assert all('1: character Lead reference' in p['text'] for p in prompts)
                            resumed=page.request.post(endpoint+'/generation-campaign',data={**config,'board_revision':rev+2})
                            assert resumed.ok,resumed.text()
                            assert resumed.json()['jobs']==[],resumed.json()
                            (proof/'r35-campaign-plan.json').write_text(json.dumps(queued,indent=2),encoding='utf-8')
                            # Archive and recreate the exact storyboard. Immutable assets
                            # are now orphaned from the live board, as after interrupted attachment.
                            rev=after_campaign['revision']
                            for command in commands:
                                response=page.request.post(endpoint+'/production-board',data={'revision':3,'board_revision':rev,'command':command})
                                assert response.ok,response.text()
                                rev=response.json()['board']['revision']
                            recovery=page.request.post(endpoint+'/generation-campaign',data={**config,'board_revision':rev})
                            assert recovery.ok,recovery.text()
                            rp=recovery.json()
                            assert rp['recoveries']==2 and rp['render_frames']==0 and rp['pixel_frames']==0,rp
                            assert [x['asset'] for x in rp['jobs']]==[s['takes'][0]['asset'] for s in after_campaign['shots'][:2]]
                            page.locator('#seqBoardLoad').click()
                            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision '+str(rev))
                            page.locator('#seqCampaignReview').click()
                            expect(page.locator('#seqCampaignStatus')).to_contain_text('2 recoverable')
                            expect(page.locator('#seqCampaignJobs')).to_contain_text('Reuse verified render')
                            for width,name in [(1280,'wide'),(860,'compact')]:
                                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                                panel=page.locator('#seqCampaignPanel')
                                assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
                                panel.screenshot(path=str(proof/f'r37-recovery-{name}.png'))
                            before_recovery=len(log)
                            page.locator('#seqCampaignRun').click()
                            expect(page.locator('#seqCampaignStatus')).to_contain_text('2 completed',timeout=90000)
                            assert len(log)==before_recovery
                            recovered=page.request.get(endpoint+'/production-board').json()['board']
                            assert recovered['revision']==rev+2 and recovered['shots']==after_campaign['shots']
                            assert page.request.get(endpoint).json()['state']==timeline_before
                            (proof/'r37-recovery-plan.json').write_text(json.dumps(rp,indent=2),encoding='utf-8')
                            # Exercise the real portrait editor/provider/registry with a
                            # synthetic 25fps test-pattern response, not neural inference.
                            spec=importlib.util.spec_from_file_location('portrait_fixture',Path('tests/test_talkinghead_r41.py').resolve())
                            portrait_fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(portrait_fixture)
                            raw=fixture_root/'portrait-25fps.mp4'
                            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=256x256:r=25:d=0.8','-c:v','libx264','-threads','1',str(raw)],check=True)
                            with portrait_fixture.server(raw.read_bytes()) as (portrait_port,portrait_log):
                                prior=os.environ.get('SKELL_TALKINGHEAD_PORT')
                                os.environ['SKELL_TALKINGHEAD_PORT']=str(portrait_port)
                                try:
                                    page.locator('#seqRefresh').click();expect(page.locator('#seqStatus')).to_contain_text('revision 3')
                                    page.locator('#seqBoardLoad').click();expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision '+str(recovered['revision']))
                                    page.locator('#seqBoardShotsTab').click()
                                    page.locator('#seqBoardShot').select_option('1')
                                    page.locator('#seqPortraitPanel').evaluate('(e)=>e.open=true')
                                    page.locator('#seqPortraitReference').select_option('lead')
                                    page.locator('#seqPortraitAudio').select_option('score')
                                    page.locator('#seqPortraitEmotion').select_option('happy')
                                    expect(page.locator('#seqPortraitGenerate')).to_be_enabled()
                                    page.locator('#seqPortraitGenerate').click()
                                    expect(page.locator('#seqPortraitStatus')).to_contain_text('Take registered',timeout=90000)
                                    actual=page.request.get(endpoint+'/production-board').json()['board']
                                    assert actual['revision']==recovered['revision']+1 and actual['shots'][0]['selected'] is None
                                    take=actual['shots'][0]['takes'][-1]
                                    assert take['asset'].startswith('talkinghead-') and take['length']==24
                                    assert page.request.get(endpoint).json()['state']==timeline_before
                                    assert portrait_log==['submit','download']
                                    asset=next(a for a in page.request.get(endpoint).json()['assets'] if a['id']==take['asset'])
                                    assert asset['talkinghead_take']['settings']['audio_layer']=='score'
                                    assert asset['has_audio'] is False
                                    media=page.request.get(endpoint+'/talkinghead-media/'+take['asset']);assert media.ok
                                    (proof/'r42-portrait-contract-fixture.mp4').write_bytes(media.body())
                                    page.wait_for_function("document.querySelector('#seqPortraitVideo').videoWidth>0")
                                    for width,name in [(1280,'wide'),(860,'compact')]:
                                        page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                                        panel=page.locator('#seqPortraitPanel')
                                        assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
                                        panel.screenshot(path=str(proof/f'r42-portrait-{name}.png'))
                                finally:
                                    if prior is None:os.environ.pop('SKELL_TALKINGHEAD_PORT',None)
                                    else:os.environ['SKELL_TALKINGHEAD_PORT']=prior
                            # Optional real 3D runtime, never substitute a fake provider.
                            import studio_emblem_takes as emblem
                            if os.environ.get('SKELL_REQUIRE_EMBLEM')=='1':assert emblem.configured(),'CI must exercise the actual emblem provider'
                            if emblem.configured():
                                page.locator('#seqRefresh').click();expect(page.locator('#seqStatus')).to_contain_text('revision 3')
                                page.locator('#seqBoardLoad').click();expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision '+str(actual['revision']))
                                page.locator('#seqBoardShotsTab').click()
                                page.locator('#seqBoardShot').select_option('1')
                                page.locator('#seqEmblemPanel').evaluate('(e)=>e.open=true')
                                page.locator('#seqEmblemFormat').select_option('preview')
                                page.locator('#seqEmblemMotion').select_option('push')
                                page.locator('#seqEmblemFinish').select_option('transform')
                                expect(page.locator('#seqEmblemGenerate')).to_be_enabled()
                                page.locator('#seqEmblemGenerate').click()
                                expect(page.locator('#seqEmblemStatus')).to_contain_text('Take registered',timeout=90000)
                                updated=page.request.get(endpoint+'/production-board').json()['board']
                                assert updated['revision']==actual['revision']+1 and updated['shots'][0]['selected'] is None
                                take=updated['shots'][0]['takes'][-1]
                                assert take['asset'].startswith('emblem-') and take['length']==24
                                assert page.request.get(endpoint).json()['state']==timeline_before
                                asset=next(a for a in page.request.get(endpoint).json()['assets'] if a['id']==take['asset'])
                                assert asset['emblem_take']['settings']['motion']=='push' and asset['has_audio'] is False
                                media=page.request.get(endpoint+'/emblem-media/'+take['asset']);assert media.ok
                                (proof/'r45-emblem-take.mp4').write_bytes(media.body())
                                page.wait_for_function("document.querySelector('#seqEmblemVideo').videoWidth>0")
                                for width,name in [(1280,'wide'),(860,'compact')]:
                                    page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                                    panel=page.locator('#seqEmblemPanel')
                                    assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
                                    geometry=page.locator('#seqEmblemVideo').evaluate('(e)=>({width:e.clientWidth,available:e.parentElement.clientWidth,aspect:e.clientWidth/e.clientHeight})')
                                    assert geometry['width']>=min(geometry['available']-20,960)-4
                                    assert abs(geometry['aspect']-16/9)<.07
                                    panel.screenshot(path=str(proof/f'r46-emblem-{name}.png'))
                        finally:
                            for k,value in env.items():
                                if value is None:os.environ.pop(k,None)
                                else:os.environ[k]=value
                finally:
                    for key,value in old_env.items():
                        if value is None:os.environ.pop(key,None)
                        else:os.environ[key]=value
            # The existing alignment engine must recover real camera scratch offsets.
            rng=np.random.default_rng(19);sr=11025;x=np.zeros(8*sr)
            for i in range(64):
                start=round(i*.125*sr);n=min(len(x)-start,round(.11*sr));u=np.arange(n)/sr
                x[start:start+n]+=.4*np.sin(2*np.pi*rng.uniform(80,3000)*u)*np.exp(-18*u)
            def sync_wav(path,samples):
                with wave.open(str(path),'wb') as f:
                    f.setparams((1,2,sr,len(samples),'NONE','not compressed'));f.writeframes((np.clip(samples,-1,1)*32767).astype('<i2').tobytes())
            path=tmp_path/'sync-mix.wav';sync_wav(path,x);broll.append({'name':'sync-mix','path':path,'keywords':['soundtrack']})
            for key,delay in [('scratch-a',1.4),('scratch-b',2.3)]:
                samples=np.r_[np.zeros(round(delay*sr)),x*.6,np.zeros(round((4-delay)*sr))]
                samples+=rng.normal(0,.0005,len(samples));audio=tmp_path/(key+'.wav');sync_wav(audio,samples)
                video=tmp_path/(key+'.mp4')
                subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=160x90:r=30:d=12','-i',str(audio),'-c:v','libx264','-threads','1','-c:a','aac','-b:a','96k','-shortest',str(video)],check=True)
                broll.append({'name':key,'path':video,'keywords':[]})
            r=page.request.post(endpoint+'/edit',data={'revision':3,'action':{'op':'put','layer':{'id':'score','kind':'music','asset':'sync-mix','at':0,'length':240,'offset':0,'gain':1,'duck':False}}})
            assert r.ok,r.text()
            page.locator('#seqRefresh').click();expect(page.locator('#seqStatus')).to_contain_text('revision 4')
            page.locator('#seqStemPanel').evaluate('(e)=>e.open=true')
            page.locator('#seqStemMix').select_option('score')
            for i,key in enumerate(['scratch-a','scratch-b']):
                row=page.locator('#seqStemPairs .stem-pair').nth(i)
                row.locator('.stem-camera').select_option(key);row.locator('.stem-camera-offset').fill('0')
            page.locator('#seqStemAlign').click()
            expect(page.locator('#seqStemAlignStatus')).to_contain_text('2 camera offsets filled',timeout=90000)
            for i,target in enumerate([1.4,2.3]):
                assert abs(float(page.locator('#seqStemPairs .stem-pair').nth(i).locator('.stem-camera-offset').input_value())-target)<.034
            assert page.request.get(endpoint).json()['revision']==4
            for width,name in [(1280,'wide'),(860,'compact')]:
                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                page.locator('#seqStemPanel').screenshot(path=str(proof/f'r28-scratch-alignment-{name}.png'))
                assert page.locator('#seqStemPanel').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.locator('#seqUndo').click();expect(page.locator('#seqStatus')).to_contain_text('revision 5')
            assert page.request.get(endpoint).json()['state']==before
            browser.close()
    finally:
        server.should_exit=True;thread.join(timeout=10)
        with lock:
            for job in jobs.values():
                if job['status']=='rendering':job['cancel']=True
        executor.shutdown(wait=True,cancel_futures=True)


def test_base_preview_request_lifecycle():
    # Exercise the actual editor code in Node with a delayed request and a
    # project/epoch switch. No full-app screenshot or native inference claim.
    source=Path('static/autoclip.js').read_text(encoding='utf-8')
    section=source[source.index("let seqPreviewKey="):source.index("on('seqPreviewAt','input'")]
    harness="""
const assert=require('node:assert/strict');
const els={};const $=id=>els[id]??=({value:'0',disabled:false,hidden:true,removeAttribute(k){delete this[k]}});
$('seqFormat').value='720p';
let studio={id:'old',busy:false},seqEpoch=1,seqState={revision:1,state:{base:{frames:120}}},seqBusy=false;
const seqSecs=n=>n/30;let resolve,reject;const post=()=>new Promise((a,b)=>{resolve=a;reject=b});
"""+section+"""
(async()=>{
 seqBasePreviewSync();const old=seqBasePreview();assert($('seqPreviewLoad').disabled);
 studio.id='new';++seqEpoch;seqBasePreviewSync();assert($('seqPreviewLoad').disabled);
 assert.match($('seqPreviewStatus').textContent,/previous/);
 resolve({image:'old',asset:'old',source_frame:0});await old;
 assert(!$('seqPreviewLoad').disabled);assert($('seqPreviewImage').hidden);assert.equal($('seqPreviewStatus').textContent,'');
 const next=seqBasePreview();resolve({image:'new',asset:'new',source_frame:0});await next;
 assert.equal($('seqPreviewImage').src,'new');assert(!$('seqPreviewLoad').disabled);
 const failed=seqBasePreview();reject(Error('network'));await failed;
 assert.match($('seqPreviewStatus').textContent,/network/);assert(!$('seqPreviewLoad').disabled);
 const stale=seqBasePreview();$('seqPreviewAt').value='30';seqBasePreviewSync();resolve({image:'stale',asset:'new',source_frame:0});await stale;
 assert($('seqPreviewImage').hidden);assert(!$('seqPreviewLoad').disabled);
})().catch(e=>{throw e});
"""
    subprocess.run(['node','-'],input=harness,text=True,check=True,timeout=20)
