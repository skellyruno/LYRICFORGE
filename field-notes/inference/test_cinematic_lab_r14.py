"""Actual Sequence Studio page, real shader take, project-scoped API and editor."""
import json, os, socket, subprocess, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright, expect
import uvicorn
import studio_sequence_api as api

def probe(path):
    data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    return {'duration':float(data['format']['duration']),'has_video':any(s['codec_type']=='video' for s in data['streams']),'has_audio':any(s['codec_type']=='audio' for s in data['streams'])}

def test_cinematic_lab_real_workflow(tmp_path,monkeypatch):
    monkeypatch.setenv('SKELL_SCENE_RENDERER',os.environ['SCENE_BACKEND'])
    source=tmp_path/'source.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=s=320x180:r=30:d=3','-c:v','libx264','-threads','1',str(source)],check=True)
    project={'kind':'clip_source','status':'ready','source_file':'source.mp4','title':'Cinematic QA','clip_suggestions':[{'start':0.,'end':3.,'score':.8,'title':'Scene QA','reasons':['Local test fixture']}]}

    app=FastAPI();jobs={};lock=threading.Lock();executor=ThreadPoolExecutor(max_workers=1);broll=[]
    def register(*args):
        job=uuid.uuid4().hex
        with lock:jobs[job]={'id':job,'status':'rendering','stage':'preparing','progress':0}
        return job
    def check_cancel(job):
        with lock:
            if jobs[job].get('cancel'):raise RuntimeError('Cancelled by you.')
    def failed(job,exc,started):
        with lock:jobs[job].update(status='error',stage='error',error=str(exc))
    app.include_router(api.build_router(project_dir=lambda pid:tmp_path,read_project=lambda pid:project,broll_library=lambda:broll,brand_asset=lambda k:None,probe_media=probe,register_job=register,executor=executor,jobs=jobs,job_lock=lock,fail_job=failed,check_cancel=check_cancel,sanitize_settings=lambda a:{}))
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
    @app.post('/api/jobs/{job}/cancel')
    def cancel_job(job:str):
        with lock:jobs[job]['cancel']=True
        return {'ok':True}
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
            b=p.chromium.launch(headless=True,args=['--use-angle=swiftshader','--enable-unsafe-swiftshader'])
            page=b.new_page(viewport={'width':1280,'height':900})
            page.set_default_timeout(20000)
            url=f'http://127.0.0.1:{port}'
            page.goto(url+'/static/index.html?desktop=1',wait_until='domcontentloaded')
            page.wait_for_function('typeof window.SkellyClips?.open === "function"')
            page.evaluate("window.SkellyClips.open('test')")
            page.locator('#clipReadyStep').wait_for(state='visible')
            page.locator('#sequencePanel > summary').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 0')
            page.locator('#cineLab > summary').click()
            expect(page.locator('#cineBackend')).to_contain_text('configured')
            page.locator('#cineTemplate').select_option('lock')
            page.locator('#cineSeconds').fill('1')
            page.locator('#cineNew').click()
            page.locator('#cineTrack').select_option('motion')
            slider=page.locator('#cinePlayhead')
            slider.focus();slider.press('Home');slider.press('ArrowRight');slider.press('ArrowRight')
            expect(page.locator('#cineFrameInfo')).to_contain_text('Frame 2 / 23')
            page.locator('#cineAdd').click()
            expect(page.locator('#cineKeys tr')).to_have_count(3)
            page.locator('#cineKeys tr').nth(1).locator('input[type=number]').nth(1).fill('0.9')
            page.locator('#cineKeys tr').nth(1).locator('input[type=number]').nth(1).press('Tab')
            def frame_text(frame):
                slider.evaluate("(e,f)=>{e.value=f;e.dispatchEvent(new Event('input',{bubbles:true}));}",frame)
                return page.locator('#cineFrameInfo').inner_text().split(' · ')[2]
            local_samples=[frame_text(i) for i in range(24)]
            expect(page.locator('#cineCompile')).to_be_enabled()
            page.locator('#cineCompile').click()
            try:expect(page.locator('#cineCurveLabel')).to_contain_text('Compiled native curve',timeout=20000)
            except AssertionError as exc:
                page.locator('#cineLab').screenshot(path=str(proof/'curve-compile-failure.png'))
                raise AssertionError('Curve compile status: '+page.locator('#cineStatus').inner_text()) from exc
            assert [frame_text(i) for i in range(24)]==local_samples
            frame_text(2)
            expect(page.locator('#cineFrameInfo')).to_contain_text('0.900')
            expect(page.locator('#cineFrameInfo')).to_contain_text('exact')
            # Preview the exact current frame without publishing any media.
            page.locator('#cineDraftFrame').click()
            expect(page.locator('#cineFrameStatus')).to_contain_text('Draft frame 2')
            expect(page.locator('#cineDraftImage')).to_be_visible()
            original=page.locator('#cineDraftImage').get_attribute('src')
            assert original.startswith('data:image/png;base64,')
            page.locator('#cineDraftFrame').click()
            expect(page.locator('#cineFrameStatus')).to_contain_text('cached')
            assert page.locator('#cineDraftImage').get_attribute('src')==original
            page.locator('#cinePresetPanel > summary').click()
            page.locator('#cinePreset').select_option('arc')
            page.locator('#cineApplyPreset').click()
            page.locator('#cinePresetPanel > summary').click()
            page.locator('#cineCompile').click()
            expect(page.locator('#cineFrameInfo')).to_contain_text('0.900')
            page.locator('#cineDraftUndo').click()
            slider.focus();slider.press('Home');slider.press('ArrowRight');slider.press('ArrowRight')
            page.locator('#cineAutoPreview').check()
            expect(page.locator('#cineFrameStatus')).to_contain_text('Draft frame 2')
            slider.evaluate("(e)=>{for(const f of [3,8,12,3]){e.value=f;e.dispatchEvent(new Event('input',{bubbles:true}));}}")
            expect(page.locator('#cineDraftImage')).to_be_visible()
            expect(page.locator('#cineFrameStatus')).to_contain_text('Draft frame 3')
            assert page.locator('#cineDraftImage').get_attribute('src')!=original
            page.locator('#cineAutoPreview').uncheck()
            state=page.request.get(url+'/api/projects/test/sequence').json()
            assert state['revision']==0 and not any(a.get('scene_settings') for a in state['assets'])
            page.locator('#cineQuality').select_option('preview')
            page.locator('#cineRender').click()
            expect(page.locator('#cineStatus')).to_contain_text('Registered scene-',timeout=90000)
            expect(page.locator('#cinePreview')).to_be_visible()
            take=page.locator('#cineTake').input_value()
            assert take.startswith('scene-')
            state=page.request.get(url+'/api/projects/test/sequence').json()
            assert state['revision']==0 and state['state']['layers']==[]
            assert any(a['id']==take and a['scene_settings']['tracks']['motion'][1]['value']==.9 for a in state['assets'])
            page.locator('#cineLoad').click()
            expect(page.locator('#cineKeys tr')).to_have_count(3)
            page.locator('#cineCompile').click()
            expect(page.locator('#cineCurveLabel')).to_contain_text('Compiled native curve')
            expect(page.locator('#cinePreviewNote')).to_contain_text('Preview matches draft')
            slider.focus();slider.press('End')
            page.wait_for_function("(()=>{const v=document.querySelector('#cinePreview');return v.readyState>=2&&!v.seeking&&Math.abs(v.currentTime-23/24)<.025})()")
            page.locator('#cineKeys tr').nth(1).locator('input[type=number]').nth(1).fill('1.1')
            page.locator('#cineCompile').click()
            expect(page.locator('#cinePreviewNote')).to_contain_text('Previous take')
            page.locator('#cineLoad').click()
            page.locator('#cineCompile').click()
            expect(page.locator('#cineCurveLabel')).to_contain_text('Compiled native curve')
            expect(page.locator('#cinePreviewNote')).to_contain_text('Preview matches draft')
            slider.focus();slider.press('Home');slider.press('ArrowRight');slider.press('ArrowRight')
            page.wait_for_function("(()=>{const v=document.querySelector('#cinePreview');return v.readyState>=3&&!v.seeking&&Math.abs(v.currentTime-2/24)<.025})()")
            assert page.locator('#cineMusic').is_disabled()
            assert page.locator('#cineMusicPanel').evaluate('(e)=>!e.open')
            page.locator('#cineLab').evaluate("(e)=>e.scrollIntoView({block:'start'})")
            page.locator('#cineDraftQuality').select_option('detail')
            page.locator('#cineDraftFrame').click()
            expect(page.locator('#cineFrameStatus')).to_contain_text('640 × 360')
            expect(page.locator('#cineDraftImage')).to_be_visible()
            page.locator('#cineDraftImage').evaluate("(img)=>img.decode()")
            page.locator('#cineLab').screenshot(path=str(proof/'r15-cinematic-lab-wide.png'))
            page.set_viewport_size({'width':860,'height':720})
            page.locator('#cineLab').evaluate("(e)=>e.scrollIntoView({block:'start'})")
            page.locator('#cineLab').screenshot(path=str(proof/'r15-cinematic-lab-compact.png'))
            assert page.locator('#cineLab').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.locator('#cinePlace').click()
            expect(page.locator('#seqKind')).to_have_value('visual')
            expect(page.locator('#seqAsset')).to_have_value(take)
            assert page.request.get(url+'/api/projects/test/sequence').json()['revision']==0
            page.locator('#seqPut').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 1')
            state=page.request.get(url+'/api/projects/test/sequence').json()
            assert state['state']['layers'][0]['asset']==take
            page.locator('#seqUndo').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 2')
            assert page.request.get(url+'/api/projects/test/sequence').json()['state']['layers']==[]
            # A long CPU scene is cancellable via the existing job API.
            page.locator('#cineTemplate').select_option('chamber')
            page.locator('#cineSeconds').fill('12');page.locator('#cineNew').click()
            page.locator('#cineQuality').select_option('720p');page.locator('#cineRender').click()
            page.locator('#cineStatus .cancel-job').wait_for(state='visible',timeout=20000)
            page.locator('#cineStatus .cancel-job').click()
            expect(page.locator('#cineStatus')).to_contain_text('Cancelled',timeout=30000)
            state=page.request.get(url+'/api/projects/test/sequence').json()
            assert state['revision']==2 and [a['id'] for a in state['assets'] if a.get('scene_settings')]==[take]
            # Actual 3D stage on the existing Sequence Studio page.
            page.locator('#cineStage > summary').click()
            stage=page.locator('#stageCanvas')
            stage.scroll_into_view_if_needed()
            expect(page.locator('#stageStatus')).to_contain_text('WebGL2 ready',timeout=30000)
            page.wait_for_function("document.querySelector('#stageCanvas').dataset.frame !== undefined")
            frame=lambda:stage.evaluate("(e)=>e.toDataURL()")
            original=frame()
            page.locator('#stageMetal').fill('0.1')
            page.locator('#stageMetal').press('Tab')
            page.wait_for_function("(p)=>document.querySelector('#stageCanvas').toDataURL()!==p",arg=original)
            page.locator('#stageAdd').click()
            expect(page.locator('#stageCount')).to_have_text('3 / 8 objects')
            page.locator('#stageRemove').click()
            expect(page.locator('#stageCount')).to_have_text('2 / 8 objects')
            page.locator('#stageCanvas').scroll_into_view_if_needed()
            page.locator('#stagePlay').click()
            expect(page.locator('#stagePlay')).to_have_text('Pause')
            page.wait_for_function("Number(document.querySelector('#stageCanvas').dataset.frame)>.2")
            page.locator('#stagePlay').click()
            expect(page.locator('#stagePlay')).to_have_text('Play')
            image=frame()
            page.locator('#stageTime').evaluate("(e)=>{e.value='3';e.dispatchEvent(new Event('input',{bubbles:true}));}")
            page.wait_for_function("(p)=>document.querySelector('#stageCanvas').dataset.frame==='3.0000'&&document.querySelector('#stageCanvas').toDataURL()!==p",arg=image)
            page.locator('#stageDraftPanel > summary').click()
            page.locator('#stageExport').click()
            draft=json.loads(page.locator('#stageJson').input_value())
            assert draft['version']==1 and len(draft['objects'])==2 and draft['objects'][0]['metal']==.1
            bad=dict(draft);bad['objects']=[]
            page.locator('#stageJson').fill(json.dumps(bad))
            page.locator('#stageImport').click()
            expect(page.locator('#stageStatus')).to_contain_text('Import rejected')
            expect(page.locator('#stageCount')).to_have_text('2 / 8 objects')
            page.locator('#stageJson').fill(json.dumps(draft))
            page.locator('#stageImport').click()
            expect(page.locator('#stageStatus')).to_contain_text('Draft imported')
            page.locator('#stageReset').click()
            page.locator('#stageDraftPanel > summary').click()
            page.locator('#stageCanvas').scroll_into_view_if_needed()
            page.wait_for_function("document.querySelector('#stageCanvas').dataset.frame==='0.0000'")
            page.set_viewport_size({'width':1280,'height':900})
            page.locator('#cineStage').evaluate("(e)=>e.scrollIntoView({block:'start'})")
            page.locator('#cineStage').screenshot(path=str(proof/'r17-stage-wide.png'))
            page.set_viewport_size({'width':860,'height':720})
            page.locator('#cineStage').evaluate("(e)=>e.scrollIntoView({block:'start'})")
            page.locator('#cineStage').screenshot(path=str(proof/'r17-stage-compact.png'))
            assert page.locator('#cineStage').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            # Render a real editable stage to a project-local take, then composite it.
            import base64, io, shutil
            import numpy as np
            from PIL import Image
            from studio_stage_scene import frame_values
            import struct
            page.locator('#stageCanvas').scroll_into_view_if_needed()
            page.locator('#stageQuality').select_option('640')
            page.locator('#stageDraftPanel > summary').click()
            page.locator('#stageExport').click()
            stage_settings=json.loads(page.locator('#stageJson').input_value())
            stage_settings['duration']=1.0
            page.locator('#stageJson').fill(json.dumps(stage_settings))
            page.locator('#stageImport').click()
            expect(page.locator('#stageStatus')).to_contain_text('Draft imported')
            page.locator('#stageDraftPanel > summary').click()
            stage.scroll_into_view_if_needed()
            page.wait_for_function("document.querySelector('#stageCanvas').width===640&&document.querySelector('#stageCanvas').dataset.frame==='0.0000'")
            snap=stage.evaluate("(e)=>e.toDataURL('image/png')")
            pixels=np.asarray(Image.open(io.BytesIO(base64.b64decode(snap.split(',')[1]))).convert('RGB'))
            s={'schema':3,'template':'stage','fps':24,'frames':24,'stage':stage_settings}
            import studio_scene_kit as kit
            raw=subprocess.check_output([os.environ['SCENE_BACKEND'],str(kit.ROOT/'stage.frag'),'640','360','1','stage-v1'],input=struct.pack('=109f',*frame_values(s,0)),stderr=subprocess.DEVNULL)
            native=np.frombuffer(raw,dtype=np.uint8).reshape(360,640,3)
            assert np.abs(pixels.astype(float)-native).mean()<3
            Image.fromarray(native).save(proof/'r18-stage-native-frame.png')
            page.locator('#stageTakePanel > summary').click()
            expect(page.locator('#stageNativeHint')).to_contain_text('configured')
            page.locator('#stageOutput').select_option('preview')
            page.locator('#stageRender').click()
            expect(page.locator('#stageJob')).to_contain_text('Registered scene-',timeout=120000)
            stage_take=page.locator('#stageTakes').input_value()
            state=page.request.get(url+'/api/projects/test/sequence').json()
            assert state['revision']==2 and not state['state']['layers']
            asset=next(a for a in state['assets'] if a['id']==stage_take)
            assert asset['scene_settings']==s and asset['duration']==1.
            assert not any(x.get_attribute('value')==stage_take for x in page.locator('#cineTake option').all())
            video=page.request.get(url+'/api/projects/test/sequence/cinematic-media/'+stage_take)
            assert video.ok
            (proof/'r18-native-stage-take.mp4').write_bytes(video.body())
            page.locator('#stageLoadTake').click()
            expect(page.locator('#stageJob')).to_contain_text('Editable copy loaded')
            expect(page.locator('#stageTakeVideo')).to_be_visible()
            page.set_viewport_size({'width':1280,'height':900})
            page.locator('#stageTakePanel').screenshot(path=str(proof/'r18-native-take-controls.png'))
            page.locator('#stageAt').fill('0.5')
            page.locator('#stagePlace').click()
            expect(page.locator('#seqAsset')).to_have_value(stage_take)
            page.locator('#seqPut').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 3')
            state=page.request.get(url+'/api/projects/test/sequence').json()
            assert state['state']['layers'][0]['asset']==stage_take
            result=page.request.post(url+'/api/projects/test/sequence/render',data={'revision':3,'format':'720p','encoder':'cpu'})
            assert result.ok,result.text()
            jobid=result.json()['job_id']
            deadline=time.monotonic()+120
            while time.monotonic()<deadline:
                job=page.request.get(url+'/api/jobs/'+jobid).json()
                if job['status'] in ('done','error','cancelled'):break
                time.sleep(.2)
            assert job['status']=='done',job
            movie=page.request.get(url+job['outputs']['video'])
            assert movie.ok
            dest=proof/'r18-sequence-composite.mp4';dest.write_bytes(movie.body())
            decoded=subprocess.check_output(['ffmpeg','-v','error','-ss','0.8','-i',str(dest),'-frames:v','1','-vf','scale=640:360','-f','rawvideo','-pix_fmt','rgb24','-'])
            composite=np.frombuffer(decoded,dtype=np.uint8).reshape(360,640,3)
            ref=subprocess.check_output(['ffmpeg','-v','error','-ss','0.3','-i',str(proof/'r18-native-stage-take.mp4'),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'])
            expected=np.frombuffer(ref,dtype=np.uint8).reshape(360,640,3)
            assert np.abs(composite.astype(float)-expected).mean()<8
            page.locator('#seqUndo').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 4')
            state=page.request.get(url+'/api/projects/test/sequence').json()
            assert not state['state']['layers'] and any(a['id']==stage_take for a in state['assets'])
            # New directed take: project-local audio, exact alignment, actual render and explicit placement.
            music=tmp_path/'sequence-music';music.mkdir(exist_ok=True)
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=80:sample_rate=16000:duration=3','-af','tremolo=f=2:d=0.8','-c:a','pcm_s16le',str(music/'music-r21.wav')],check=True)
            r=page.request.post(url+'/api/projects/test/sequence/edit',data={'revision':4,'action':{'op':'put','layer':{'id':'score','kind':'music','asset':'music-r21','at':0,'length':90,'offset':0,'gain':.7,'fade_in':0,'fade_out':0,'duck':False}}})
            assert r.ok,r.text()
            page.locator('#seqRefresh').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 5')
            page.locator('#stageMusic').select_option('score')
            expect(page.locator('#stageRender')).to_have_text('Render music-directed take')
            page.locator('#stageAt').fill('0.5')
            page.locator('#stageRender').click()
            expect(page.locator('#stageJob')).to_contain_text('Music-directed',timeout=120000)
            directed=page.locator('#stageTakes').input_value()
            state=page.request.get(url+'/api/projects/test/sequence').json()
            assert state['revision']==5 and len(state['state']['layers'])==1
            asset=next(a for a in state['assets'] if a['id']==directed)
            assert asset['scene_direction']['at']==15 and not asset['has_audio'] and directed!=stage_take
            # Capture a decoded frame, not the native video loading overlay.
            page.wait_for_function("document.querySelector('#stageTakeVideo').readyState>=1")
            page.locator('#stageTakeVideo').evaluate("(v)=>{v.currentTime=.25;}")
            page.wait_for_function("(()=>{const v=document.querySelector('#stageTakeVideo');return v.readyState>=2&&!v.seeking&&Math.abs(v.currentTime-.25)<.05})()")
            page.locator('#stageTakePanel').screenshot(path=str(proof/'r21-directed-take-wide.png'))
            page.set_viewport_size({'width':860,'height':720})
            page.locator('#stageTakePanel').screenshot(path=str(proof/'r21-directed-take-compact.png'))
            assert page.locator('#cineStage').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.locator('#stageAt').fill('1')
            page.locator('#stagePlace').click()
            expect(page.locator('#stageJob')).to_contain_text('Soundtrack timing changed')
            page.locator('#stageAt').fill('0.5')
            page.locator('#stagePlace').click()
            expect(page.locator('#seqAsset')).to_have_value(directed)
            page.locator('#seqPut').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 6')
            state=page.request.get(url+'/api/projects/test/sequence').json()
            assert len(state['state']['layers'])==2 and state['state']['layers'][1]['asset']==directed
            page.locator('#cineStage > summary').click()
            expect(page.locator('#stagePlay')).to_have_text('Play')
            # R22: real soundtrack analysis, existing media, one atomic edit and undo.
            page.locator('#seqUndo').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 7')
            footage=tmp_path/'production-footage.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=30:d=3','-vf','hue=h=115','-c:v','libx264','-threads','1',str(footage)],check=True)
            broll.append({'name':'production-footage','path':footage,'keywords':[]})
            black=tmp_path/'black-footage.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=black:s=320x180:r=30:d=3','-c:v','libx264','-threads','1',str(black)],check=True)
            broll.append({'name':'a-black','path':black,'keywords':[]})
            page.locator('#seqRefresh').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 7')
            page.locator('#seqCuePanel > summary').click()
            page.locator('#seqCueTrack').select_option('score')
            page.locator('#seqPlanLyrics').locator('..').locator('summary').click()
            page.locator('#seqPlanLyrics').fill('[00:00.00] Original first line\n[00:01.50] Original second line')
            expect(page.locator('#seqPlanFinish')).to_be_checked()
            page.locator('#seqPlanReview').click()
            expect(page.locator('#seqPlanResult')).to_contain_text('proposed shots',timeout=30000)
            expect(page.locator('#seqPlanApply')).to_be_enabled()
            expect(page.locator('#seqPlanSave')).to_be_enabled()
            expect(page.locator('#seqPlanResult')).to_contain_text('2 imported lyric lines')
            expect(page.locator('#seqPlanResult')).to_contain_text('finishing keys')
            expect(page.locator('#seqPlanResult')).not_to_contain_text('Available cutaway: a-black')
            before=page.request.get(url+'/api/projects/test/sequence').json()
            assert before['revision']==7 and len(before['state']['layers'])==1
            page.locator('#seqCuePanel').screenshot(path=str(proof/'r23-production-plan.png'))
            assert page.locator('#seqCuePanel').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.set_viewport_size({'width':1280,'height':900})
            page.locator('#seqCuePanel').screenshot(path=str(proof/'r23-production-plan-wide.png'))
            assert page.locator('#seqCuePanel').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.locator('#seqPlanApply').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 8')
            after=page.request.get(url+'/api/projects/test/sequence').json()
            assert after['state']['layers'][0]==before['state']['layers'][0]
            assert after['state']['layers'][1]['asset']=='production-footage'
            assert len(after['state']['layers'][1]['camera'])>=2
            layer=after['state']['layers'][1];assert 2<=len(layer['effects'])<=16
            page.locator('#seqTracks').get_by_role('button',name='Edit',exact=True).last.click()
            assert json.loads(page.locator('#seqFxKeys').input_value())==layer['effects']
            page.locator('#seqCancelEdit').click()
            result=page.request.post(url+'/api/projects/test/sequence/render',data={'revision':8,'format':'720p','encoder':'cpu'})
            assert result.ok,result.text()
            jobid=result.json()['job_id'];deadline=time.monotonic()+120
            while time.monotonic()<deadline:
                job=page.request.get(url+'/api/jobs/'+jobid).json()
                if job['status'] in ('done','error','cancelled'):break
                time.sleep(.2)
            assert job['status']=='done',job
            movie=page.request.get(url+job['outputs']['video'])
            assert movie.ok
            dest=proof/'r23-production-edit.mp4';dest.write_bytes(movie.body())
            meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(dest)]))
            assert any(s['codec_type']=='audio' for s in meta['streams'])
            assert any(s['codec_type']=='video' and int(s['nb_frames'])==90 for s in meta['streams'])
            def image_at(path):
                return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-ss','1','-i',str(path),'-frames:v','1','-vf','scale=320:180','-f','rawvideo','-pix_fmt','rgb24','-']),dtype=np.uint8)
            assert np.abs(image_at(dest).astype(float)-image_at(source)).mean()>10
            page.locator('#seqUndo').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 9')
            assert page.request.get(url+'/api/projects/test/sequence').json()['state']['layers']==before['state']['layers']
            # R24: persistent creative board and measured alternative selection.
            page.locator('#seqPlanReview').click()
            expect(page.locator('#seqPlanResult')).to_contain_text('proposed shots',timeout=30000)
            page.locator('#seqBoardPanel > summary').click()
            page.locator('#seqBoardLoad').click()
            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 0')
            page.locator('#seqBoardSave').click()
            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 1')
            page.locator('.board-concept > summary').click()
            page.locator('#seqBoardConcept').fill('A restrained performance portrait')
            page.locator('#seqBoardConceptSave').click()
            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 2')
            page.locator('.board-concept > summary').click()
            page.locator('#seqBoardName').fill('Performance reference')
            page.locator('#seqBoardAsset').select_option('production-footage')
            page.locator('#seqBoardRefAdd').click()
            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 3')
            page.locator('#seqBoardRefs').get_by_role('button',name='View frame').click()
            page.wait_for_function("document.querySelector('#seqBoardImage').naturalWidth>0")
            page.locator('#seqBoardPanel').evaluate("(e)=>e.scrollIntoView({block:'center'})")
            page.locator('#seqBoardPanel').screenshot(path=str(proof/'r24-references-wide.png'))
            page.set_viewport_size({'width':860,'height':720})
            page.locator('#seqBoardPanel').evaluate("(e)=>e.scrollIntoView({block:'center'})")
            page.locator('#seqBoardPanel').screenshot(path=str(proof/'r24-references-compact.png'))
            page.set_viewport_size({'width':1280,'height':900})
            page.locator('#seqBoardShotsTab').click()
            page.locator('#seqBoardAssignments input').check()
            page.locator('#seqBoardAssign').click()
            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 4')
            page.locator('#seqBoardAsset').select_option('a-black')
            page.locator('#seqBoardTakeAdd').click()
            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 5',timeout=30000)
            expect(page.locator('#seqBoardTakes')).to_contain_text('No qualifying measured window')
            page.locator('#seqScoutPanel > summary').click()
            page.locator('#seqScoutQuery').fill('production')
            page.locator('#seqScoutRun').click()
            expect(page.locator('#seqScoutStatus')).to_contain_text('cache hits',timeout=90000)
            expect(page.locator('#seqScoutResults')).to_contain_text('production-footage')
            page.locator('#seqScoutResults').get_by_role('button',name='View frame').first.click()
            page.wait_for_function("document.querySelector('#seqScoutImage').naturalWidth>0")
            page.locator('#seqScoutPanel').screenshot(path=str(proof/'r27-scout-wide.png'))
            page.set_viewport_size({'width':860,'height':720})
            page.locator('#seqScoutPanel').screenshot(path=str(proof/'r27-scout-compact.png'))
            page.set_viewport_size({'width':1280,'height':900})
            page.locator('#seqScoutRun').click()
            expect(page.locator('#seqScoutStatus')).to_contain_text('1 cache hit',timeout=90000)
            page.locator('#seqScoutResults').get_by_role('button',name='Register take').first.click()
            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 6',timeout=30000)
            page.locator('#seqScoutPanel > summary').click()
            page.once('dialog',lambda d:d.accept())
            expect(page.locator('#seqBoardAccept')).to_be_enabled()
            page.locator('#seqBoardAccept').click()
            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 7')
            # The board is taller than the scrollable viewport. Capture real visible top and bottom,
            # not an element screenshot that cuts through the fixed editor header.
            page.locator('#seqBoardPanel > summary').evaluate("(e)=>e.scrollIntoView({block:'start',behavior:'instant'})")
            page.screenshot(path=str(proof/'r24-production-board-wide.png'))
            page.locator('#seqBoardAssemble').evaluate("(e)=>e.scrollIntoView({block:'center',behavior:'instant'})")
            for field in ('#seqCamKeys','#seqIntent'):
                assert page.locator(field).evaluate("e=>getComputedStyle(e).backgroundColor")=='rgb(25, 34, 29)'
            page.screenshot(path=str(proof/'r24-production-board-wide-actions.png'))
            assert page.locator('#seqBoardPanel').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.set_viewport_size({'width':860,'height':720})
            # The board is taller than the scrollable viewport. Capture real visible top and bottom,
            # not an element screenshot that cuts through the fixed editor header.
            page.locator('#seqBoardPanel > summary').evaluate("(e)=>e.scrollIntoView({block:'start',behavior:'instant'})")
            page.screenshot(path=str(proof/'r24-production-board-compact.png'))
            page.locator('#seqBoardAssemble').evaluate("(e)=>e.scrollIntoView({block:'center',behavior:'instant'})")
            page.screenshot(path=str(proof/'r24-production-board-compact-actions.png'))
            assert page.locator('#seqBoardPanel').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            saved=page.request.get(url+'/api/projects/test/sequence/production-board').json()
            assert saved['board']['shots'][0]['references']==[saved['board']['references'][0]['id']]
            assert saved['board']['shots'][0]['selected']==2 and saved['sequence_revision']==9
            page.locator('#seqBoardPlace').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 10')
            placed=page.request.get(url+'/api/projects/test/sequence').json()
            assert placed['state']['layers'][0]==before['state']['layers'][0]
            assert placed['state']['layers'][1]['id']=='board-shot-1'
            assert placed['state']['layers'][1]['asset']=='production-footage'
            page.locator('#seqUndo').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 11')
            page.locator('#seqBoardLoad').click()
            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 7')
            assert page.request.get(url+'/api/projects/test/sequence').json()['state']['layers']==before['state']['layers']
            page.on('dialog',lambda d:d.accept())
            page.locator('#seqBoardAssemble').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 12')
            assembled=page.request.get(url+'/api/projects/test/sequence').json()
            expect(page.locator('#seqBoardAssemble')).to_be_disabled()
            assert assembled['state']['base']['frames']==before['state']['base']['frames']
            assert assembled['state']['base']['pieces'][0]['asset']=='production-footage'
            assert assembled['state']['layers']==before['state']['layers']
            result=page.request.post(url+'/api/projects/test/sequence/render',data={'revision':12,'format':'720p','encoder':'cpu'})
            assert result.ok,result.text()
            jobid=result.json()['job_id'];deadline=time.monotonic()+120
            while time.monotonic()<deadline:
                job=page.request.get(url+'/api/jobs/'+jobid).json()
                if job['status'] in ('done','error','cancelled'):break
                time.sleep(.2)
            assert job['status']=='done',job
            movie=page.request.get(url+job['outputs']['video']);assert movie.ok
            dest=proof/'r24-assembled-edit.mp4';dest.write_bytes(movie.body())
            meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(dest)]))
            assert any(s['codec_type']=='video' and int(s['nb_frames'])==90 for s in meta['streams'])
            assert any(s['codec_type']=='audio' and abs(float(s['duration'])-3)<.05 for s in meta['streams'])
            assert np.abs(image_at(dest).astype(float)-image_at(source)).mean()>10
            page.locator('#seqUndo').click()
            expect(page.locator('#seqStatus')).to_contain_text('revision 13')
            page.locator('#seqBoardLoad').click()
            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 7')
            page.locator('#seqBoardArchive').click()
            expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 8')
            archived=page.request.get(url+'/api/projects/test/sequence/production-board/archive/7')
            assert archived.ok and archived.json()==saved['board']
            b.close()
    finally:
        server.should_exit=True;thread.join(timeout=10)
        with lock:
            for job in jobs.values():
                if job['status']=='rendering':job['cancel']=True
        executor.shutdown(wait=True,cancel_futures=True)
