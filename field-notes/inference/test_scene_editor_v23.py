import base64, hashlib, io, json, shutil, subprocess, threading
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest
from studio_mv_scene_editor import build_router, DEFAULT


def setup_app(root, render=None, app=None):
    root.mkdir(exist_ok=True)
    source=root/'source.mp4'
    if not source.exists():
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-t','2','-c:v','libx264','-pix_fmt','yuv420p','-threads','2',str(source)],check=True,timeout=30)
    jobs={};errors={}
    def register(*_):
        key=f'{len(jobs)+1:032x}';jobs[key]={};return key
    class Inline:
        def submit(self,f):f()
    def fail(j,e,_):jobs[j].update(status='error',error=str(e));errors[j]=e
    if app is None:app=FastAPI()
    def probe(p):
        r=json.loads(subprocess.run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(p)],capture_output=True,check=True,timeout=30).stdout)
        video=next((s for s in r['streams'] if s['codec_type']=='video'),{});return {'width':video.get('width',0),'height':video.get('height',0),'duration':float(r['format']['duration']),'has_video':any(s['codec_type']=='video' for s in r['streams']),'has_audio':any(s['codec_type']=='audio' for s in r['streams'])}
    app.include_router(build_router(project_dir=lambda _:root,read_project=lambda _:{'kind':'clip_source','status':'ready','source_file':'source.mp4'},probe_media=probe,register_job=register,executor=Inline(),jobs=jobs,job_lock=threading.Lock(),fail_job=fail,check_cancel=lambda _:None,sanitize_settings=lambda _: {},render_recipe=render))
    @app.get('/api/jobs/{job}')
    def status(job:str):return jobs[job]
    return app,jobs,errors


def png():
    im=Image.new('RGBA',(64,96));d=ImageDraw.Draw(im);d.ellipse((12,4,52,36),fill=(230,200,40,255));d.rectangle((22,36,42,90),fill=(230,200,40,255));b=io.BytesIO();im.save(b,format='PNG');return b.getvalue()


def test_scene_editor_revision_and_export(tmp_path):
    calls=[]
    def controlled_renderer(recipe,dest,**kw):
        calls.append(recipe);shutil.copyfile(recipe['sources']['original'],dest);return {'frames':recipe['frames']}
    app,jobs,errors=setup_app(tmp_path,controlled_renderer);client=TestClient(app);url='/api/projects/test/scene-shot';source=tmp_path/'source.mp4';before=hashlib.sha256(source.read_bytes()).hexdigest()
    assert client.get(url).json()['revision']==0
    assert client.post(url+'/asset',files={'file':('bad.png',b'invalid','image/png')}).status_code==422
    a=client.post(url+'/asset',files={'file':('sprite.png',png(),'image/png')}).json()['asset']
    assert client.get(url).json()['assets']==[a]
    scene={**DEFAULT,'asset':a,'frames':12}
    assert client.post(url+'/edit',json={'revision':0,'op':'save','scene':{**scene,'asset':'../source.mp4'}}).status_code==422
    assert client.post(url+'/edit',json={'revision':0,'op':'save','scene':{**scene,'start':1.9}}).status_code==422
    assert client.post(url+'/edit',json={'revision':0,'op':'save','scene':scene}).json()['revision']==1
    assert client.post(url+'/edit',json={'revision':0,'op':'undo'}).status_code==409
    assert client.post(url+'/edit',json={'revision':1,'op':'undo'}).json()['scene'] is None
    assert client.post(url+'/edit',json={'revision':2,'op':'redo'}).json()['scene']==scene
    assert client.post(url+'/reference',json={'start':0.25}).status_code==200
    assert base64.b64decode(client.post(url+'/reference',json={'start':0.25}).json()['image']).startswith(b'\xff\xd8')
    assert client.post(url+'/reference',json={'start':3}).status_code==422
    r=client.post(url+'/render',json={'revision':3,'quality':'preview'});assert r.status_code==200,r.text
    j=jobs[r.json()['job_id']];assert j['status']=='done',errors
    assert calls[-1]['frames']==12 and calls[-1]['size']==[640,360]
    assert client.get(j['outputs']['video']).status_code==200
    assert client.post(url+'/render',json={'revision':2,'quality':'720p'}).status_code==409
    assert hashlib.sha256(source.read_bytes()).hexdigest()==before
    assert not (tmp_path/'sequence.json').exists()


def test_scene_failed_render_and_changed_asset(tmp_path):
    def fail(recipe,dest,**kw):
        dest.write_bytes(b'partial');raise ValueError('Unstable participant visibility')
    app,jobs,errors=setup_app(tmp_path,fail);c=TestClient(app);url='/api/projects/test/scene-shot';a=c.post(url+'/asset',files={'file':('sprite.png',png(),'image/png')}).json()['asset']
    s={**DEFAULT,'asset':a};assert c.post(url+'/edit',json={'revision':0,'op':'save','scene':s}).status_code==200
    r=c.post(url+'/render',json={'revision':1,'quality':'preview'});j=r.json()['job_id'];assert jobs[j]['status']=='error';assert c.get(url+'/output/'+j+'.mp4').status_code==404
    (tmp_path/'participant-shots'/a).write_bytes(b'tampered');assert c.post(url+'/render',json={'revision':1,'quality':'preview'}).status_code==422


def controlled_depth_recipe(recipe,dest,**kw):
    import numpy as np
    from studio_mv_scene_render import render_recipe
    class DepthFixture:
        def infer(self,frame):
            h,w=frame.shape[:2];d=np.full((h,w),.3,np.float32);d[h//4:3*h//4,w//2:3*w//4]=.85;return d
    return render_recipe(recipe,dest,depth_factory=DepthFixture,**kw)


def test_scene_editor_recipe_pipeline(tmp_path):
    app,jobs,errors=setup_app(tmp_path,controlled_depth_recipe);c=TestClient(app);url='/api/projects/test/scene-shot';a=c.post(url+'/asset',files={'file':('sprite.png',png(),'image/png')}).json()['asset']
    scene={**DEFAULT,'asset':a,'frames':6};assert c.post(url+'/edit',json={'revision':0,'op':'save','scene':scene}).status_code==200
    r=c.post(url+'/render',json={'revision':1,'quality':'preview'});assert r.status_code==200
    j=jobs[r.json()['job_id']];assert j['status']=='done',errors
    assert j['outputs']['report']['frames']==6
    assert j['outputs']['report']['shots'][0]['mode']=='participant'
    assert j['outputs']['report']['shots'][0]['min_visible']>=.18
    assert c.get(j['outputs']['video']).status_code==200
    out=tmp_path/'participant-shots'/(r.json()['job_id']+'.mp4')
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(out),'-f','null','-'],check=True,timeout=30)


def test_scene_editor_browser(tmp_path):
    import socket,time
    import uvicorn
    from playwright.sync_api import sync_playwright
    from test_tracked_sequence_ui import make_app
    app=make_app(tmp_path);app,jobs,errors=setup_app(tmp_path,controlled_depth_recipe,app=app)
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(app,log_level='warning'));thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        assert server.started
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={'width':1280,'height':900})
            page.goto(f'http://127.0.0.1:{port}/static/index.html?desktop=1',wait_until='domcontentloaded')
            page.wait_for_function('typeof window.SkellyClips?.open === "function"')
            page.evaluate("window.SkellyClips.open('test')");page.locator('#clipReadyStep').wait_for(state='visible');page.locator('#sequencePanel > summary').click()
            page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 0')")
            panel=page.locator('#seqParticipantPanel');panel.locator('summary').click()
            def field(k):return panel.locator('[data-scene="'+k+'"]')
            page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 0')")
            field('file').set_input_files({'name':'sprite.png','mimeType':'image/png','buffer':png()});field('upload').click()
            page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('Artwork imported')")
            field('frames').fill('6');field('reference').click();field('image').wait_for(state='visible');page.wait_for_function("document.querySelector('[data-scene=image]').naturalWidth>0");field('target').select_option('first')
            box=field('image').bounding_box();page.mouse.click(box['x']+box['width']*.4,box['y']+box['height']*.8)
            assert abs(float(field('x').input_value())-.4)<.02
            field('save').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 1')")
            field('undo').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 2')")
            field('redo').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 3')")
            field('reference').click();field('image').wait_for(state='visible');panel.screenshot(path='scene-participant-editor.png')
            page.set_viewport_size({'width':860,'height':720});panel.screenshot(path='scene-participant-compact.png');assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.set_viewport_size({'width':1280,'height':900});field('preview').click();field('output').locator('video').wait_for(state='visible',timeout=60000)
            assert 'Rendered 6 frames' in field('status').inner_text();panel.screenshot(path='scene-participant-preview.png')
            from test_scene_animation_v25 import animated_png
            field('file').set_input_files({'name':'atlas.png','mimeType':'image/png','buffer':animated_png()});field('upload').click()
            page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('Artwork imported')")
            field('columns').fill('3');field('rows').fill('2');field('camera').select_option('1');assert field('frames').get_attribute('max')=='120';assert field('contact').is_enabled()
            for k,v in [('x','.35'),('y','.70'),('end_x','.40'),('end_y','.70'),('anchor_x','.25'),('anchor_y','.65')]:field(k).fill(v)
            field('reference').click();field('image').wait_for(state='visible');page.wait_for_function("document.querySelector('[data-scene=image]').naturalWidth>0")
            field('target').select_option('region');rect=field('image').bounding_box();page.mouse.click(rect['x']+.16*rect['width'],rect['y']+.20*rect['height']);page.mouse.click(rect['x']+.74*rect['width'],rect['y']+.76*rect['height'])
            assert field('track-box').is_visible() and abs(float(field('track_w').input_value())-.58)<.02
            field('save').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 4')")
            field('undo').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 5')");assert field('camera').input_value()=='0'
            field('redo').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 6')");assert field('camera').input_value()=='1' and field('columns').input_value()=='3'
            field('reference').click();field('image').wait_for(state='visible');panel.screenshot(path='scene-animation-editor.png')
            page.set_viewport_size({'width':860,'height':720});panel.screenshot(path='scene-animation-compact.png');assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.set_viewport_size({'width':1280,'height':900});field('preview').click();field('output').locator('video').wait_for(state='visible',timeout=60000)
            assert 'Rendered 6 frames' in field('status').inner_text();panel.screenshot(path='scene-animation-preview.png')
            assert page.request.get(f'http://127.0.0.1:{port}/api/projects/test/sequence').json()['revision']==0
            field('quality').select_option('native');field('export').click()
            use=field('output').get_by_role('button',name='Use in timeline');use.wait_for(state='visible',timeout=60000)
            use.click();page.wait_for_function("document.querySelector('#seqAsset').value.startsWith('scene-')")
            assert page.locator('#seqKind').input_value()=='visual'
            assert abs(float(page.locator('#seqLength').input_value())-7/30)<.001
            assert page.locator('#seqOffset').input_value()=='0'
            page.locator('#seqAt').fill('0.5')
            page.locator('#seqPut').click();page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 1')")
            saved=page.request.get(f'http://127.0.0.1:{port}/api/projects/test/sequence').json()
            assert saved['state']['layers'][0]['length']==7 and saved['state']['layers'][0]['kind']=='visual'
            rail=page.locator('#seqTracks')
            assert 'Scene · ' in rail.inner_text() and saved['state']['layers'][0]['asset'] not in rail.inner_text()
            rail.screenshot(path='scene-timeline-layer.png')
            page.set_viewport_size({'width':860,'height':720});assert rail.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            rail.screenshot(path='scene-timeline-compact.png')
            page.set_viewport_size({'width':1280,'height':900})
            page.locator('#seqUndo').click();page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 2')")
            assert not page.request.get(f'http://127.0.0.1:{port}/api/projects/test/sequence').json()['state']['layers']
            field('file').set_input_files({'name':'live.png','mimeType':'image/png','buffer':png()});field('upload').click()
            page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('Artwork imported')")
            field('columns').fill('1');field('rows').fill('1');field('camera').select_option('0')
            assert field('frames').get_attribute('max')=='288' and not field('contact').is_enabled()
            field('frames').fill('8');field('start').fill('0.33');field('snap').click();assert abs(float(field('start').input_value())-1/3)<1e-6;field('live').click()
            page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 3')")
            saved=page.request.get(f'http://127.0.0.1:{port}/api/projects/test/sequence').json()
            assert saved['state']['layers'][0]['kind']=='participant' and saved['state']['layers'][0]['length']==10
            rail.screenshot(path='scene-live-layer.png')
            rail.get_by_role('button',name='Edit',exact=True).click()
            page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('Editing live timeline layer')")
            field('height').fill('.3');field('live').click()
            page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 4')")
            assert page.request.get(f'http://127.0.0.1:{port}/api/projects/test/sequence').json()['state']['layers'][0]['scene']['height']==.3
            field('reference').click();field('image').wait_for(state='visible');panel.screenshot(path='scene-live-editor.png')
            page.set_viewport_size({'width':860,'height':720});assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            panel.screenshot(path='scene-live-compact.png')
            page.locator('#seqUndo').click();page.wait_for_function("document.querySelector('#seqStatus').textContent.includes('revision 5')")
            assert page.request.get(f'http://127.0.0.1:{port}/api/projects/test/sequence').json()['state']['layers'][0]['scene']['height']!=.3
            assert page.request.get(f'http://127.0.0.1:{port}/api/projects/test/scene-shot').json()['revision']==6
            field('cancel-live').click()
            page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 6')")
            field('camera').select_option('2');field('exposure').select_option('1')
            assert field('surface-hint').is_visible() and not field('tracking-hint').is_visible()
            field('save').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 7')")
            assert page.request.get(f'http://127.0.0.1:{port}/api/projects/test/scene-shot').json()['scene']['camera']==2
            field('undo').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 8')")
            assert field('camera').input_value()=='1' and field('exposure').input_value()=='0'
            field('redo').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 9')")
            assert field('camera').input_value()=='2' and field('exposure').input_value()=='1'
            page.set_viewport_size({'width':1280,'height':1600})
            field('reference').click();field('image').wait_for(state='visible')
            page.wait_for_function("document.querySelector('[data-scene=image]').naturalWidth>0")
            panel.screenshot(path='scene-stationary-editor.png')
            page.set_viewport_size({'width':860,'height':720})
            assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            field('export').scroll_into_view_if_needed()
            assert field('export').is_enabled()
            assert field('surface-hint').is_visible()
            page.set_viewport_size({'width':860,'height':1400})
            panel.screenshot(path='scene-stationary-compact.png')
            field('exposure').select_option('2');field('save').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 10')")
            assert page.request.get(f'http://127.0.0.1:{port}/api/projects/test/scene-shot').json()['scene']['exposure']==2
            field('undo').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 11')");assert field('exposure').input_value()=='1'
            field('redo').click();page.wait_for_function("document.querySelector('[data-scene=status]').textContent.includes('revision 12')");assert field('exposure').input_value()=='2'
            field('reference').click();field('image').wait_for(state='visible');panel.screenshot(path='scene-ambient-compact.png')
            assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
            page.set_viewport_size({'width':1280,'height':1600});panel.screenshot(path='scene-ambient-editor.png')
            browser.close()
    finally:server.should_exit=True;thread.join(timeout=10)
