import hashlib
import subprocess
from pathlib import Path
import numpy as np
import pytest
from PIL import Image
from studio_analog_optics import animate,spread,crop_center
from studio_analog_palette import samples,compare
from studio_export_headroom import deliver,measure
import studio_sequence_render as renderer
import studio_sequence_quality as quality
import studio_sequence as seq
import studio_analog_ritual as analog


def ff(*args):
    return subprocess.check_output(['ffmpeg','-v','error','-nostdin',*map(str,args)],timeout=45)


def test_animated_optical_material_is_seeded_and_bounded(tmp_path):
    for kind in ('leader','burn'):
        paths=[]
        for tag in ('a','b'):
            folder=tmp_path/(kind+tag);animate(kind,57,16,folder)
            frames=sorted(folder.glob('*.png'));assert len(frames)==16
            paths.append([hashlib.sha256(p.read_bytes()).hexdigest() for p in frames])
        assert paths[0]==paths[1] and len(set(paths[0]))==16
        im=np.asarray(Image.open(tmp_path/(kind+'a')/'0008.png'))
        assert im.shape==(360,640,4) and im[:,:,3].max()<=220


def test_whole_film_coverage_and_motion_safety():
    rows=[(x,x+120) for x in range(0,18000,30)]
    chosen=list(spread(rows,0,18000));assert len(chosen)==len(rows)==len(set(chosen))
    assert min(x[0] for x in chosen[:6])==0 and max(x[0] for x in chosen[:6])>=13000
    assert crop_center([[30,.32,.59],[60,.33,.64]],30,90)==.5
    assert crop_center([[30,.1,.85]],30,90) is None
    assert crop_center([],30,90) is None
    s={'base':{'frames':5400},'layers':[],'transitions':[]}
    plan=analog.propose(s,{'cuts':list(range(180,5400,180)),'flashes':[],'mirrors':[],'motion_windows':[]})
    ev=plan['treatment']['events'];assert any(e['kind']=='diptych' for e in ev)
    assert not any(e['kind'].startswith('mirror-') for e in ev)
    assert any(e['at']>3600 for e in ev);assert analog.validate(plan['treatment'],5400)==plan['treatment']


def test_actual_palette_and_cutaway_ranking(tmp_path):
    import studio_cinematic_music as music
    assets={}
    for key,color in [('source','0x3c8040'),('a-warm','0xba4228'),('z-green','0x448644')]:
        path=tmp_path/(key+'.mp4');ff('-f','lavfi','-i',f'color=c={color}:s=160x90:r=30:d=6','-c:v','libx264','-threads','1',path)
        assets[key]={'path':path,'duration':6.,'has_video':True,'keywords':['forest'] if key=='z-green' else []}
    ref=samples(assets['source'],0,60);green=samples(assets['z-green'],0,60);warm=samples(assets['a-warm'],0,60)
    assert compare(green,ref)>compare(warm,ref)+.3
    # Same technical quality. Palette evidence and authored tags choose a
    # consistent environment, never rescue an unqualified candidate.
    state=seq.initial(assets);result={'style':'analog_ritual','timeline_start':0,'shots':[{'start':0,'end':90,'framing':'wide','review_lyric_split':False}], 'effect_frames':[[1,0,0,0]]*180}
    rows=music.cutaway_actions(result,state,assets,quality_scan=lambda a,n:[(.8,0)])
    assert rows[0]['layer']['asset']=='z-green' and result['take_evidence'][0]['palette_similarity']>.7
    assert samples({'path':tmp_path/'missing.mp4'},0,60)==()


def test_lossless_delivery_true_peak_and_packet_copy(tmp_path):
    source=tmp_path/'mix.mov';safe=tmp_path/'safe.mp4'
    ff('-f','lavfi','-i','testsrc2=s=160x90:r=30:d=2','-f','lavfi','-i','aevalsrc=1.6*sin(2*PI*997*t):s=48000:d=2',
       '-ac','2','-c:v','libx264','-threads','1','-c:a','pcm_f32le','-video_track_timescale','30000','-movie_timescale','48000',source)
    report=deliver(source,safe,60,renderer.run)
    assert report['before_dbtp']>-1 and report['after_dbtp']<=-1 and report['attenuation_db']>0
    assert measure(safe)==report['after_dbtp'] and quality.verify(safe,60,160,90)['audio_packet_clock_verified']
    def packets(path):return [p['data_hash'] for p in quality.probe(path,'-select_streams','v:0','-show_packets','-show_data_hash','sha256','-show_entries','packet=data_hash')['packets']]
    assert packets(source)==packets(safe)
    quiet=tmp_path/'quiet.mov';ff('-i',source,'-map','0:v','-map','0:a','-c:v','copy','-af','volume=-20dB','-c:a','pcm_f32le',quiet)
    report=deliver(quiet,tmp_path/'quiet.mp4',60,renderer.run)
    assert report['attenuation_db']==0 and report['attempts']==0


def test_actual_diptych_retains_full_picture_and_exact_clock(tmp_path):
    p=tmp_path/'source.mp4';o=tmp_path/'out.mp4'
    ff('-f','lavfi','-i','testsrc2=s=320x180:r=30:d=4','-c:v','libx264','-threads','1',p)
    assets={'source':{'path':p,'duration':4.,'has_video':True,'has_audio':False}}
    state=seq.initial(assets);state['analog_ritual']={'strength':.65,'seed':57,'matte':False,'events':[{'kind':'diptych','at':30,'length':30}]}
    r=renderer.render(state,assets,o,width=320,height=180)
    assert r['review']['frames']==120 and r['review']['audio_packet_clock_verified'] and r['headroom']['attenuation_db']==0
    a=np.frombuffer(ff('-ss','1.5','-i',o,'-frames:v','1','-pix_fmt','rgb24','-threads','1','-f','rawvideo','-'),np.uint8).reshape(180,320,3).astype(np.float32)
    assert np.mean(np.abs(a[:,0:160]-a[:,160:][:,::-1]))<8
    assert a[:38].max()<18 and a[45:135].max()>180


def test_echo_preserves_content_clock_outside_event(tmp_path):
    source=tmp_path/'moving.mp4'
    ff('-f','lavfi','-i','testsrc2=s=160x90:r=30:d=4','-c:v','libx264','-threads','1',source)
    a={'source':{'path':source,'duration':4.,'has_video':True,'has_audio':False}}
    baseline=seq.initial(a);baseline['analog_ritual']={'strength':.65,'seed':57,'matte':False,'events':[]}
    treated=seq.initial(a);treated['analog_ritual']={**baseline['analog_ritual'],'events':[{'kind':'echo','at':40,'length':30}]}
    paths=[tmp_path/'control.mp4',tmp_path/'echo.mp4']
    for s,p in zip((baseline,treated),paths):renderer.render(s,a,p,width=160,height=90)
    def decode(path):return np.frombuffer(ff('-i',path,'-an','-pix_fmt','rgb24','-threads','1','-f','rawvideo','-'),np.uint8).reshape(120,90,160,3).astype(np.float32)
    base,echo=map(decode,paths)
    for n in (20,32,75,90,110):
        aligned=np.mean(np.abs(base[n]-echo[n]));delayed=np.mean(np.abs(base[n-12]-echo[n]))
        assert aligned<delayed*.55,(n,aligned,delayed)
    assert np.mean(np.abs(base[45:65]-echo[45:65]))>1
