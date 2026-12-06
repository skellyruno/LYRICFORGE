"""Production capability, review and poster regressions using actual decoded media."""
from types import SimpleNamespace
import copy
import io
import subprocess
from PIL import Image
import pytest
from studio_cycles_quality import QUALITY_SCRIPT
from studio_blender_takes import SCRIPT
from studio_take_poster import poster,_decode
from studio_generation_campaign import plan,shot_eligible
from test_generation_campaign_r35 import fixture
from test_generation_recovery_r37 import asset


def test_cycles_runtime_capabilities():
    scope={};exec(QUALITY_SCRIPT,scope);configure=scope['configure_quality']
    compile(SCRIPT,'render.py','exec')
    class MissingOIDN(SimpleNamespace):
        def __setattr__(self,key,value):
            if key=='denoiser':raise TypeError('enum not found in ()')
            super().__setattr__(key,value)
    for cycles,expected in [(MissingOIDN(samples=4),'unavailable'),(SimpleNamespace(samples=200,denoising_use_gpu=True,denoising_input_passes='RGB'),'oidn-cpu')]:
        layer=SimpleNamespace(cycles=SimpleNamespace(use_denoising=True))
        result=configure(SimpleNamespace(cycles=cycles,view_layers=[layer]))
        assert result['denoiser']==expected and 16<=result['samples']<=96
        assert cycles.use_denoising==(expected=='oidn-cpu')==layer.cycles.use_denoising
        assert cycles.use_adaptive_sampling and result['adaptive_threshold']==.035
        if expected=='oidn-cpu':assert not cycles.denoising_use_gpu and cycles.denoising_input_passes=='RGB_ALBEDO_NORMAL'


def test_real_poster_version_cache_and_orientation(tmp_path):
    for w,h in [(640,360),(360,640),(512,512)]:
        movie=tmp_path/f'{w}x{h}.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'testsrc2=s={w}x{h}:r=30:d=0.8','-c:v','libx264','-threads','1',str(movie)],check=True)
        before=_decode.cache_info();first=poster(movie,24);second=poster(movie,24)
        assert first==second and _decode.cache_info().hits==before.hits+1
        im=Image.open(io.BytesIO(first));assert im.format=='JPEG' and abs(im.width/im.height-w/h)<.01
        assert im.width<=960 and im.height<=540
        movie.write_bytes(b'changed')
        with pytest.raises(ValueError,match='decode'):poster(movie,24)


def test_challengers_preserve_selections_and_resume():
    args=fixture();board,rev,assets,review,templates=args
    for s,row in zip(board['shots'],review['direction']['shots']):
        s['takes']=[{'id':1,'asset':f'original-{s["id"]}','quality':.8}]
        row.update(status='suggested',take=1,can_generate=False)
    board['shots'][1]['selected']=1
    review['direction']['shots'][2]['status']='protected'
    board['shots'][3]['takes']*=8
    before=copy.deepcopy(args)
    assert not plan(*args,direction='Alternate')['jobs']
    q=plan(*args,direction='Alternate',mode='challenge')
    assert args==before and q['mode']=='challenge' and len(q['jobs'])==1
    task=q['jobs'][0];assert task['shot']==1 and task['baseline_take']==1 and task['frames']==90
    assert task['references']==['room','hero'] and 'alternate cinematic interpretation' in task['prompt']
    assets['comfy-resume']=asset(task)
    recovered=plan(*args,direction='Alternate',mode='challenge',budget=1)['jobs'][0]
    assert recovered['action']=='recover' and recovered['asset']=='comfy-resume'
    board['shots'][0]['takes'].append({'id':2,'asset':'comfy-resume','quality':.85})
    assert not plan(*args,direction='Alternate',mode='challenge')['jobs']
    assert plan(*args,direction='Alternate',mode='challenge',seed=1)['jobs'][0]['action']=='generate'
    assert not shot_eligible(board['shots'][0],{'status':'protected','take':1},'challenge')
    with pytest.raises(ValueError,match='mode'):plan(*args,direction='Alternate',mode='unknown')


def test_challenge_api_real_media_contract(tmp_path,monkeypatch):
    """Actual HTTP provider contract and conform; fixture footage, not neural inference."""
    import json
    from threading import Lock
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import studio_sequence_api as api
    import studio_cinematic_board as board
    import studio_sequence as seq
    from test_comfy_takes_r29 import media,fixture_server,setup
    source=tmp_path/'source.mp4';score=tmp_path/'score.wav'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=30:d=3','-c:v','libx264','-threads','1',str(source)],check=True)
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=f=440:r=48000:d=3',str(score)],check=True)
    def probe(path):
        info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
        return {'duration':float(info['format']['duration']),'has_video':any(s['codec_type']=='video' for s in info['streams']),'has_audio':any(s['codec_type']=='audio' for s in info['streams'])}
    # Original media and a separate reviewed candidate avoid reusing the base.
    other=tmp_path/'candidate.mp4';other.write_bytes(source.read_bytes())
    a={k:{'path':p,**probe(p)} for k,p in [('source',source),('candidate',other),('score',score)]}
    store=seq.Store(tmp_path,a);state=store.mutate(0,{'op':'put','layer':{'id':'score','kind':'music','asset':'score','at':0,'length':90,'offset':0,'gain':1,'duck':False}})['state']
    bs=board.Store(tmp_path)
    bs.edit(0,{'op':'save_plan','layer':'score','style':'performance','shots':[{'start':0,'end':24,'framing':'wide','motion':'flow'},{'start':24,'end':90,'framing':'medium','motion':'flow'}]},state,a)
    bs.edit(1,{'op':'reference','id':'set','kind':'location','name':'Stage','asset':'candidate','frame':0},state,a)
    bs.edit(2,{'op':'assign','shot':1,'references':['set']},state,a)
    initial=bs.edit(3,{'op':'take','shot':1,'asset':'candidate','offset':0},state,a)
    assert initial['shots'][0]['takes'][0]['quality'] is not None
    data,_=media(tmp_path)
    png=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss','0.000000000','-i',str(other),'-frames:v','1','-an','-vf','scale=384:216:force_original_aspect_ratio=decrease','-threads','1','-f','image2pipe','-vcodec','png','-'],timeout=15)
    jobs={};job='a'*32
    class Inline:
        def submit(self,f):f()
    def register(*args):jobs[job]={};return job
    def fail(j,e,started):jobs[j].update(status='error',error=str(e))
    app=FastAPI();app.include_router(api.build_router(project_dir=lambda p:tmp_path,read_project=lambda p:{'kind':'clip_source','status':'ready','source_file':'source.mp4'},broll_library=lambda:[{'name':'candidate','path':other,'keywords':[]},{'name':'score','path':score,'keywords':['soundtrack']}],brand_asset=lambda k:None,probe_media=probe,register_job=register,executor=Inline(),jobs=jobs,job_lock=Lock(),fail_job=fail,check_cancel=lambda j:None,sanitize_settings=lambda a:{}))
    client=TestClient(app);url='/api/projects/test/sequence/generation-campaign'
    with fixture_server(data,png) as (port,log,_):
        setup(tmp_path,monkeypatch,port)
        request={'revision':1,'board_revision':4,'direction':'New visual interpretation','seed':55,'limit':1,'mode':'challenge'}
        r=client.post(url,json=request);assert r.status_code==200,r.text
        q=r.json();assert q['jobs'][0]['baseline_take']==1,q
        r=client.post(url,json={**request,'plan_id':q['plan_id']});assert r.status_code==200,r.text
        assert jobs[job]['status']=='done',jobs[job]
        final=bs.get();s=final['shots'][0]
        assert final['revision']==5 and s['selected'] is None and len(s['takes'])==2
        assert s['takes'][0]==initial['shots'][0]['takes'][0] and s['takes'][1]['asset'].startswith('comfy-')
        assert jobs[job]['outputs']['completed'][0]['quality'] is not None
        assert [x[0] for x in log]==['upload','prompt','history','view']
