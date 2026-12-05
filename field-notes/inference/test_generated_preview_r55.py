"""Actual editor and real registered MP4. No Blender runtime needed for playback QA."""
import os
from pathlib import Path
import json
import socket
import threading
import time
import subprocess
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright,expect
import uvicorn
import studio_sequence_api as api
import studio_blender_takes as registry
import studio_cinematic_board as board
import studio_sequence as seq


def probe(path):
    r=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    return {'duration':float(r['format']['duration']),'has_video':any(x['codec_type']=='video' for x in r['streams']),'has_audio':any(x['codec_type']=='audio' for x in r['streams'])}


def test_registered_preview_poster_and_playback(tmp_path):
    source=tmp_path/'source.mp4';score=tmp_path/'score.wav';movie=tmp_path/'preview.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=30:d=12','-c:v','libx264','-threads','1',str(source)],check=True)
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=f=440:r=48000:d=3',str(score)],check=True)
    prior=os.getenv('SKELL_TEST_PREVIEW_MEDIA')
    if prior:
        import shutil;shutil.copyfile(prior,movie)
    else:
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=640x360:r=30:d=0.8','-c:v','libx264','-threads','1','-movflags','+faststart',str(movie)],check=True)
    key=registry.publish(tmp_path,movie,{'template':'stage','frames':24,'width':640,'height':360,'engine':'workbench'},1,[])
    a={'source':{'path':source,**probe(source)},'score':{'path':score,**probe(score)},**registry.assets(tmp_path)}
    store=seq.Store(tmp_path,a)
    view=store.mutate(0,{'op':'put','layer':{'id':'score','kind':'music','asset':'score','at':0,'length':90,'offset':0,'gain':1,'duck':False}})
    state=view['state'];bs=board.Store(tmp_path)
    bs.edit(0,{'op':'save_plan','layer':'score','style':'performance','shots':[{'start':0,'end':24,'framing':'wide','motion':'flow'},{'start':24,'end':90,'framing':'medium','motion':'flow'}]},state,a)
    bs.edit(1,{'op':'take','shot':1,'asset':key,'offset':0},state,a)
    data={'kind':'clip_source','status':'ready','source_file':'source.mp4','title':'Generated preview QA','clip_suggestions':[]}
    app=FastAPI();executor=ThreadPoolExecutor(max_workers=1)
    app.include_router(api.build_router(project_dir=lambda p:tmp_path,read_project=lambda p:data,broll_library=lambda:[{'name':'score','path':score,'keywords':['soundtrack']}],brand_asset=lambda k:None,probe_media=probe,register_job=lambda *a:'unused',executor=executor,jobs={},job_lock=threading.Lock(),fail_job=lambda *a:None,check_cancel=lambda *a:None,sanitize_settings=lambda a:{}))
    @app.get('/api/projects/test')
    def info():return data
    @app.get('/api/projects/test/source')
    def original():return FileResponse(source,media_type='video/mp4')
    @app.get('/api/clips/capabilities')
    def caps():return {}
    app.mount('/static',StaticFiles(directory='static'),name='static')
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(app,log_level='warning'))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,executable_path=os.getenv('SKELL_TEST_CHROMIUM') or None,args=['--use-angle=swiftshader','--enable-unsafe-swiftshader'])
            page=browser.new_page(viewport={'width':1280,'height':900});page.set_default_timeout(15000)
            media=[];page.on('request',lambda r:media.append(r.url) if '/blender-media/' in r.url else None)
            page.goto(f'http://127.0.0.1:{port}/static/index.html?desktop=1',wait_until='domcontentloaded')
            page.wait_for_function('typeof window.SkellyClips?.open === "function"');page.evaluate("window.SkellyClips.open('test')")
            page.locator('#clipReadyStep').wait_for(state='visible')
            page.locator('#sequencePanel > summary').click();expect(page.locator('#seqStatus')).to_contain_text('revision 1')
            page.locator('#seqAnalogPanel > summary').click();page.locator('#seqAnalogReview').click()
            expect(page.locator('#seqAnalogStatus')).to_contain_text('proposed optical accents',timeout=60000)
            assert store.get()['revision']==1
            row=page.locator('#seqAnalogEvents .analog-event').first
            row.get_by_role('button',name='Preview').click()
            image=page.locator('#seqAnalogPreviewImage');expect(image).to_be_visible(timeout=30000)
            page.wait_for_function("document.querySelector('#seqAnalogPreviewImage').naturalWidth===960")
            assert store.get()['revision']==1
            assert image.evaluate('i=>i.clientWidth>=i.parentElement.clientWidth-22')
            proof=Path(os.getenv('SCENE_PROOF_DIR','scene-proof'));proof.mkdir(parents=True,exist_ok=True)
            page.locator('#seqAnalogPanel').screenshot(path=str(proof/'r58-optical-preview-wide.png'))
            page.set_viewport_size({'width':860,'height':720})
            assert image.evaluate('i=>i.clientWidth>=i.parentElement.clientWidth-22')
            page.locator('#seqAnalogPanel').screenshot(path=str(proof/'r58-optical-preview-compact.png'))
            method=row.get_by_role('combobox',name='Optical event type');options=method.locator('option').all()
            other=next(o.get_attribute('value') for o in options if o.get_attribute('value')!=method.input_value())
            method.select_option(other);expect(image).to_be_hidden()
            row.get_by_role('button',name='Preview').click();expect(image).to_be_visible(timeout=30000)
            page.locator('#seqAnalogApply').click();expect(page.locator('#seqStatus')).to_contain_text('revision 2')
            assert 'analog_ritual' in store.snapshot(2)
            page.locator('#seqAnalogRemove').click();expect(page.locator('#seqStatus')).to_contain_text('revision 3')
            assert 'analog_ritual' not in store.snapshot(3)
            page.locator('#seqAnalogPanel > summary').click()
            page.locator('#seqBoardPanel > summary').click();page.locator('#seqBoardLoad').click();expect(page.locator('#seqBoardStatus')).to_contain_text('Board revision 2')
            page.locator('#seqBoardShotsTab').click();page.locator('#seqBoardTakes').get_by_role('button',name='Preview').click()
            video=page.locator('#seqBlenderVideo');play=page.locator('#seqBlenderPlay');expect(play).to_be_visible()
            page.wait_for_function("(()=>{const v=document.querySelector('#seqBlenderVideo');return v.poster.includes('?poster=true')&&v.clientHeight>100&&!v.hasAttribute('src')&&!v.controls})()")
            assert video.evaluate("v=>new Promise(resolve=>{const i=new Image();i.onload=()=>resolve(i.naturalWidth>0);i.onerror=()=>resolve(false);i.src=v.poster})")
            assert media and all('?poster=true' in url for url in media),media
            proof=Path(os.getenv('SCENE_PROOF_DIR','scene-proof'));proof.mkdir(parents=True,exist_ok=True)
            for width,height in ((1280,900),(860,720)):
                page.set_viewport_size({'width':width,'height':height})
                assert abs(video.evaluate('v=>v.clientWidth/v.clientHeight')-16/9)<.07
                page.locator('#seqBlenderPanel > summary').scroll_into_view_if_needed()
                page.screenshot(path=str(proof/f'r55-poster-editor-{width}.png'))
            play.click();page.wait_for_function("(()=>{const v=document.querySelector('#seqBlenderVideo');return v.controls&&v.readyState>=2&&v.videoWidth===640&&v.currentTime>0})()")
            assert any('?poster=true' not in url for url in media)
            page.locator('#seqBoardShot').select_option('2');expect(video).to_be_hidden();expect(play).to_be_hidden()
            assert video.evaluate("v=>!v.hasAttribute('poster')&&!v.hasAttribute('src')")
            assert bs.get()['revision']==2
            browser.close()
    finally:
        server.should_exit=True;thread.join(10);executor.shutdown(wait=True,cancel_futures=True);sock.close()
