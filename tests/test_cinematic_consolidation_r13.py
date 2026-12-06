"""Render actual bundled shader scenes and independent cinematic layers."""
import json, os, subprocess
from pathlib import Path
import numpy as np
import pytest
from PIL import Image
import studio_scene_kit as kit
import studio_scene_assets as registry
import studio_cinematic_tracks as tracks
import studio_sequence as seq
import studio_cinematic_layers as cine
import studio_sequence_render as renderer

def make_scene(template,frames=6):
    return dict(schema=2,template=template,frames=frames,fps=24,tracks={
        name:[dict(frame=0,value=lo if name in ('camera','motion','angle') else 1.,ease='spline',locked=True),
              dict(frame=frames-1,value=hi if name in ('camera','motion','angle') else 1.,ease='linear',locked=True)]
        for name,(lo,hi) in tracks.FIELDS.items()})

@pytest.mark.parametrize('template',['chamber','lock','seal'])
def test_real_template_render(template,tmp_path):
    backend=os.environ.get('SCENE_BACKEND')
    if not backend:pytest.skip('Native scene renderer exercised in dedicated cinematic CI')
    scene=make_scene(template);video=tmp_path/f'{template}.mp4'
    kit.render(scene,video,backend=backend,width=640,height=360)
    raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(video),'-f','rawvideo','-pix_fmt','rgb24','-'])
    pixels=np.frombuffer(raw,dtype=np.uint8).reshape(6,360,640,3)
    assert pixels.std()>4 and np.abs(pixels[0].astype(float)-pixels[-1]).mean()>1
    key=registry.publish(tmp_path,scene,video,640,360)
    assert registry.assets(tmp_path)[key]['scene_settings']==scene
    if os.getenv('SCENE_PROOF_DIR'):
        dest=Path(os.environ['SCENE_PROOF_DIR']);dest.mkdir(parents=True,exist_ok=True)
        Image.fromarray(pixels[2]).save(dest/f'{template}.png')
    with pytest.raises(FileExistsError):registry.publish(tmp_path,scene,video,640,360)
    with registry.assets(tmp_path)[key]['path'].open('ab') as f:f.write(b'x')
    with pytest.raises(ValueError):registry.assets(tmp_path)

def test_backend_configuration_and_budget(monkeypatch,tmp_path):
    monkeypatch.delenv('SKELL_SCENE_RENDERER',raising=False);assert kit.configured_backend() is None
    monkeypatch.setenv('SKELL_SCENE_RENDERER',str(tmp_path/'missing'));assert kit.configured_backend() is None
    s=make_scene('seal',181)
    with pytest.raises(ValueError):kit.render_size(s,'2160p')
    assert kit.render_size(s,'720p')==(1280,720)

def camera_keys():return [{'frame':0,'zoom':1,'x':.45,'y':.5,'ease':'smooth'},{'frame':89,'zoom':1.2,'x':.55,'y':.5,'ease':'linear'}]
def title_value():return {'text':'SKELLIERE\nskellyr.uno','x':.5,'y':.75,'size':.065,'style':'serif','color':'gold'}
def ff(*args):subprocess.run(['ffmpeg','-hide_banner','-v','error','-y',*map(str,args)],check=True)
@pytest.fixture
def assets(tmp_path):
    p=tmp_path/'base.mp4';ff('-f','lavfi','-i','testsrc2=s=320x180:r=30:d=3','-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=3','-c:v','libx264','-threads',1,'-c:a','aac','-shortest',p)
    v=tmp_path/'view.mp4';ff('-f','lavfi','-i','testsrc2=s=320x180:r=30:d=3','-an','-c:v','libx264','-threads',1,v)
    return {'source':{'path':p,'duration':3.,'has_video':True,'has_audio':True},'view':{'path':v,'duration':3.,'has_video':True,'has_audio':False}}
def make_state(a):
    s=seq.initial(a)
    s=seq.apply(s,{'op':'put','layer':{'id':'camera','kind':'visual','asset':'view','at':0,'length':90,'offset':0,'fade':0,'camera':camera_keys()}},a)
    return seq.apply(s,{'op':'put','layer':{'id':'caption','kind':'title','at':15,'length':60,'title':title_value(),'fade_in':4,'fade_out':5}},a)
def test_ripple_camera_source_anchor(assets):
    s=make_state(assets);q=seq.apply(s,{'op':'ripple','instruction':'cut 1 to 2'},assets)
    assert q['base']['frames']==60
    cam=[x for x in q['layers'] if x['kind']=='visual'];assert [x['offset'] for x in cam]==[0,60]
    assert cam[0]['camera']==cam[1]['camera'];assert cine.sample(cam[1]['camera'],cam[1]['offset'])==cine.sample(s['layers'][0]['camera'],60)
    assert all('offset' not in x for x in q['layers'] if x['kind']=='title');seq.validate(q,assets)
def test_real_layers_render(assets,tmp_path):
    s=make_state(assets);out=tmp_path/'real.mp4';renderer.render(s,assets,out,width=640,height=360)
    j=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out)]));v=next(x for x in j['streams'] if x['codec_type']=='video');a=next(x for x in j['streams'] if x['codec_type']=='audio');assert v['nb_frames']=='90' and float(a['duration'])==pytest.approx(3.,abs=.04)
    p=tmp_path/'frame.png';ff('-ss',1.5,'-i',out,'-frames:v',1,p)
    im=Image.open(p).convert('RGB').crop((160,220,480,330))
    pixels=np.asarray(im)
    assert np.any((pixels[:,:,0]>130)&(pixels[:,:,1]>90)&(pixels[:,:,1]<190)&(pixels[:,:,2]<130))
def test_stems_overlap_without_ducking(assets,tmp_path):
    s=seq.initial(assets)
    for name,gain in [('a',.12),('b',.15)]:
        s=seq.apply(s,{'op':'put','layer':{'id':name,'kind':'stem','asset':'source','at':0,'length':90,'gain':gain,'duck':True}},assets)
    assert len(s['layers'])==2 and all(not x['duck'] for x in s['layers'])
    q=seq.apply(s,{'op':'ripple','instruction':'cut 1 to 2'},assets);assert len(q['layers'])==4 and q['base']['frames']==60
    out=tmp_path/'stems.mp4';renderer.render(s,assets,out,width=320,height=180);assert out.stat().st_size>1000
def test_uhd_export_config():
    import studio_sequence_api as api
    assert api.Request(revision=0,format='2160p').format=='2160p' and api.SEQUENCE_FORMATS['2160p']==(3840,2160)
