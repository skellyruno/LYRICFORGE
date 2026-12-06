"""Exercise the existing Clip Studio page against a real project-scoped sequence API."""
import base64, socket, subprocess, threading, time
from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
import uvicorn
import studio_sequence_api as api
from test_tracked_graphic import footage


def make_app(tmp_path):
    raw=tmp_path/'source.mp4';footage(raw)
    project={'kind':'clip_source','status':'ready','source_file':'source.mp4','title':'Tracking QA','clip_suggestions':[]}
    class Inline:
        def submit(self, f):f()
    app=FastAPI()
    app.include_router(api.build_router(project_dir=lambda pid:tmp_path,read_project=lambda pid:project,broll_library=lambda:[],brand_asset=lambda k:None,probe_media=lambda p:{'has_video':True,'has_audio':False,'duration':2.},register_job=lambda *a:'a'*32,executor=Inline(),jobs={'a'*32:{}},job_lock=threading.Lock(),fail_job=lambda *a:None,check_cancel=lambda j:None,sanitize_settings=lambda a:{}))
    @app.get('/api/projects/test')
    def info():return project
    @app.get('/api/clips/capabilities')
    def caps():return {}
    app.mount('/static',StaticFiles(directory='static'),name='static')
    return app


def test_preview_endpoint(tmp_path):
    app=make_app(tmp_path);client=TestClient(app);url='/api/projects/test/sequence'
    assert client.get(url).status_code==200
    good=client.post(url+'/tracking-frame',json={'revision':0,'at':6,'format':'720p'})
    assert good.status_code==200 and base64.b64decode(good.json()['image']).startswith(b'\xff\xd8')
    suggested=client.post(url+'/tracking-frame',json={'revision':0,'at':6,'discover':'surface'})
    assert suggested.status_code==200 and suggested.json()['candidates'] and suggested.json()['checked_frames']==30
    assert client.post(url+'/tracking-frame',json={'revision':0,'at':60}).status_code==422
    assert client.post(url+'/tracking-frame',json={'revision':1,'at':6}).status_code==409
    assert client.post(url+'/tracking-frame',json={'revision':0,'at':6,'format':'../file'}).status_code==422


def test_browser_region_drag(tmp_path):
    app=make_app(tmp_path);sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(app,log_level='warning'));thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            page=browser.new_page(viewport={'width':1280,'height':900})
            page.goto(f'http://127.0.0.1:{port}/static/index.html?desktop=1',wait_until='domcontentloaded')
            page.wait_for_function('typeof window.SkellyClips?.open === "function"')
            page.evaluate("window.SkellyClips.open('test')")
            page.locator('#clipReadyStep').wait_for(state='visible')
            page.locator('#sequencePanel > summary').click()
            page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 0')")
            page.locator('#seqKind').select_option('tracked')
            page.locator('#seqAt').fill('0.2');page.locator('#seqLength').fill('1.2')
            page.locator('#seqTrackText').fill('SKELL MOTION')
            page.locator('#seqTrackDiscover').select_option('surface')
            page.locator('#seqTrackPreview').click()
            frame=page.locator('#seqTrackFrame');frame.wait_for(state='visible')
            proposal=page.locator('#seqTrackCandidates button').first
            assert proposal.get_attribute('aria-pressed')=='true'
            assert '1.2s checked' in page.locator('#seqTrackPreviewStatus').inner_text()
            assert page.locator('#seqTrackMode').input_value()=='perspective'
            page.locator('#seqTrackStyle').select_option('subject')
            assert page.locator('#seqTrackMode').input_value()=='pose'
            assert page.locator('#seqSubjectHint').is_visible()
            page.locator('#seqTracking').screenshot(path='selected-performer-controls.png')
            page.locator('#seqTrackMode').select_option('perspective')
            page.locator('#seqTrackStyle').select_option('behind')
            assert page.locator('#seqModelHint').is_visible()
            page.locator('#seqTracking').screenshot(path='performer-model-controls.png')
            page.locator('#seqTrackStyle').select_option('lettering')
            assert page.locator('#seqSceneHint').is_visible()
            page.locator('#seqTracking').screenshot(path='tracked-lettering-controls.png')
            page.locator('#seqTrackStyle').select_option('scene')
            assert page.locator('#seqSceneHint').is_visible()
            page.set_viewport_size({'width':860,'height':720})
            page.locator('#seqTracking').screenshot(path='tracked-discovery-compact.png')
            assert page.locator('#seqTracking').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.set_viewport_size({'width':1280,'height':900})
            page.locator('#seqTracking').screenshot(path='tracked-discovery-editor.png')
            frame.scroll_into_view_if_needed();r=frame.bounding_box();assert r and r['width']>100
            page.mouse.move(r['x']+.16*r['width'],r['y']+.20*r['height']);page.mouse.down()
            page.mouse.move(r['x']+.74*r['width'],r['y']+.76*r['height'],steps=8);page.mouse.up()
            assert .55<float(page.locator('#seqTrackW').input_value())<.61
            assert .53<float(page.locator('#seqTrackH').input_value())<.59
            page.locator('#seqTracking').screenshot(path='tracked-region-editor.png')
            page.locator('#seqPut').click()
            page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 1')")
            assert 'SKELL MOTION' in page.locator('#seqTracks').inner_text()
            saved=page.request.get(f'http://127.0.0.1:{port}/api/projects/test/sequence').json()
            assert saved['state']['layers'][0]['style']=='scene'
            page.locator('#seqTracks').screenshot(path='tracked-timeline-lane.png')
            page.locator('#seqUndo').click();page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 2')")
            assert 'SKELL MOTION' not in page.locator('#seqTracks').inner_text()
            page.locator('#seqKind').select_option('editorial');page.locator('#seqEditorialMode').select_option('ghost')
            page.locator('#seqEditorialPulse').check();page.locator('#seqEditorialOpacity').fill('0.5')
            assert page.locator('#seqEditorialGhost').is_visible() and page.locator('#seqAsset').is_disabled()
            page.locator('#seqEditorial').screenshot(path='editorial-controls.png')
            page.locator('#seqPut').click();page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 3')")
            saved=page.request.get(f'http://127.0.0.1:{port}/api/projects/test/sequence').json()['state']['layers'][0]
            assert saved['kind']=='editorial' and saved['mode']=='ghost' and saved['pulse'] is True and saved['opacity']==.5
            page.locator('#seqTracks').screenshot(path='editorial-timeline.png')
            page.get_by_role('button',name='Delayed ghost',exact=True).click();assert page.locator('#seqEditorialPulse').is_checked()
            page.locator('#seqEditorialMode').select_option('collage');assert not page.locator('#seqEditorialGhost').is_visible()
            page.locator('#seqPut').click();page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 4')")
            page.locator('#seqUndo').click();page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 5')")
            assert 'Delayed ghost' in page.locator('#seqTracks').inner_text()
            browser.close()
    finally:
        server.should_exit=True;thread.join(timeout=5);sock.close()

def test_music_direction_controls(tmp_path):
    app=make_app(tmp_path);sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(app,log_level='warning'));thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            page=browser.new_page(viewport={'width':1280,'height':900})
            page.goto(f'http://127.0.0.1:{port}/static/index.html?desktop=1',wait_until='domcontentloaded')
            page.wait_for_function('typeof window.SkellyMake?.open === "function" && !!window.SkellyUI')
            page.evaluate("window.SkellyMake.open('mv')")
            form=page.locator('#makeForm');form.wait_for(state='visible')
            page.locator('[name=direction]').select_option('rural')
            lyrics=page.locator('[name=lyrics_lrc]')
            lyrics.fill('[00:01.50]into the *dark*')
            assert lyrics.input_value()=='[00:01.50]into the *dark*'
            for width,name in [(1280,'wide'),(860,'compact')]:
                page.set_viewport_size({'width':width,'height':900 if width==1280 else 720})
                field=lyrics.locator('..')
                field.screenshot(path='r44-lyrics-'+name+'.png')
                assert field.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.set_viewport_size({'width':1280,'height':900})
            page.locator('[name=direction]').select_option('golden')
            page.locator('[name=direction_secondary]').select_option('noir')
            page.locator('[name=direction_blend]').evaluate("e=>{e.value=65;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));}")
            assert '35% primary' in page.locator('.direction-mix-value').inner_text()
            page.locator('#mvCreative summary').click()
            page.locator('[name=camera]').select_option('clean')
            page.locator('[name=grade]').select_option('auto')
            page.locator('[name=accents]').select_option('off')
            page.locator('[name=timing]').select_option('narrative')
            assert page.locator('[name=timing]').input_value()=='narrative'
            page.locator('[name=performance_mode]').select_option('motion')
            page.locator('[name=source_clock]').select_option('synchronized')
            page.locator('[name=ending_hold]').select_option('10')
            assert page.locator('[name=ending_hold]').input_value()=='10'
            page.locator('[name=ending_hold]').select_option('0')
            page.locator('[name=source_clock]').select_option('scratch')
            assert page.locator('[name=source_clock]').input_value()=='scratch'
            page.locator('[name=lowlight]').select_option('auto')
            page.locator('[name=audio_copy]').check()
            page.locator('#mvCreative').screenshot(path='performance-creative-controls.png')
            page.locator('[name=opening_direction]').select_option('daylight')
            page.locator('[name=ending_direction]').select_option('emerald')
            page.locator('#mvCreative').evaluate('(e)=>e.open=false')
            page.locator('#mvSignature summary').click()
            page.locator('[name=emblem_opening]').select_option('late_reveal')
            page.locator('[name=emblem_accents]').select_option('overlay')
            page.locator('[name=emblem_ending]').select_option('dissolve')
            page.locator('[name=emblem_ink]').select_option('white')
            page.locator('[name=emblem_size]').select_option('large')
            page.locator('[name=emblem_ending_seconds]').select_option('3')
            assert page.locator('[name=emblem_ending_seconds]').input_value()=='3'
            page.locator('[name=emblem_ink]').select_option('custom')
            assert page.locator('[name=emblem_hex]').is_visible()
            page.locator('[name=emblem_hex]').fill('#67bd44')
            from PIL import Image
            mark=tmp_path/'custom.png';im=Image.new('RGBA',(32,32));im.paste((103,189,68,255),(4,4,28,28));im.save(mark)
            page.locator('[name=emblem_assets]').set_input_files([str(mark)])
            page.locator('#mvSignature').screenshot(path='custom-emblem-controls.png')
            page.locator('[name=emblem_ink]').select_option('white')
            assert not page.locator('[name=emblem_hex]').is_visible()
            assert page.locator('#mvSignature img').evaluate('(e)=>e.complete&&e.naturalWidth>0')
            page.locator('#mvSignature').screenshot(path='music-emblem-editor.png')
            page.locator('#mvSignature').evaluate('(e)=>e.open=false')
            assert page.locator('[name=direction_blend]').input_value()=='65'
            page.locator('#makeForm').scroll_into_view_if_needed()
            form.screenshot(path='music-direction-editor.png')
            page.set_viewport_size({'width':860,'height':720})
            page.locator('#makeForm').scroll_into_view_if_needed()
            form.screenshot(path='music-direction-compact.png')
            page.locator('#mvSignature summary').click()
            page.locator('#mvSignature').screenshot(path='music-emblem-compact.png')
            assert form.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            browser.close()
    finally:
        server.should_exit=True;thread.join(timeout=5);sock.close()
