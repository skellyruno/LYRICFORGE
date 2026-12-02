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

    app=FastAPI();jobs={};lock=threading.Lock();executor=ThreadPoolExecutor(max_workers=1)
    def register(*args):
        job=uuid.uuid4().hex
        with lock:jobs[job]={'id':job,'status':'rendering','stage':'preparing','progress':0}
        return job
    def check_cancel(job):
        with lock:
            if jobs[job].get('cancel'):raise RuntimeError('Cancelled by you.')
    def failed(job,exc,started):
        with lock:jobs[job].update(status='error',stage='error',error=str(exc))
    app.include_router(api.build_router(project_dir=lambda pid:tmp_path,read_project=lambda pid:project,broll_library=lambda:[],brand_asset=lambda k:None,probe_media=probe,register_job=register,executor=executor,jobs=jobs,job_lock=lock,fail_job=failed,check_cancel=check_cancel,sanitize_settings=lambda a:{}))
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
            page.locator('#cineCompile').click()
            expect(page.locator('#cineCurveLabel')).to_contain_text('Compiled native curve')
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
            page.locator('#cineStage > .stage-section > summary').click()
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
            page.locator('#cineStage > .stage-section > summary').click()
            page.locator('#stageCanvas').scroll_into_view_if_needed()
            page.wait_for_function("document.querySelector('#stageCanvas').dataset.frame==='0.0000'")
            page.set_viewport_size({'width':1280,'height':900})
            page.locator('#cineStage').evaluate("(e)=>e.scrollIntoView({block:'start'})")
            page.locator('#cineStage').screenshot(path=str(proof/'r17-stage-wide.png'))
            page.set_viewport_size({'width':860,'height':720})
            page.locator('#cineStage').evaluate("(e)=>e.scrollIntoView({block:'start'})")
            page.locator('#cineStage').screenshot(path=str(proof/'r17-stage-compact.png'))
            assert page.locator('#cineStage').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.locator('#cineStage > summary').click()
            expect(page.locator('#stagePlay')).to_have_text('Play')
            assert page.request.get(url+'/api/projects/test/sequence').json()['revision']==2
            b.close()
    finally:
        server.should_exit=True;thread.join(timeout=10)
        with lock:
            for job in jobs.values():
                if job['status']=='rendering':job['cancel']=True
        executor.shutdown(wait=True,cancel_futures=True)
