"""Reusable, real-engine creative film regression. No private media or models.

Run from the repository root with a compiled native scene backend:
  PYTHONPATH=. python scripts/render_creative_campaign.py --backend /path/to/renderer --out campaign-proof
Optional --studio-captures points to genuine Skell Studio native capture PNGs.
"""
import argparse
import copy
import hashlib
import json
import math
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import studio_scene_kit as scene_kit
import studio_sequence as seq
import studio_sequence_render as renderer
import studio_cinematic_music as music
import studio_cinematic_board as board
import studio_cinematic_captions as captions
import studio_sequence_deep_review as deep
import studio_take_comparison as comparison

FPS=30
SIZE=(640,360)
N=90
TOTAL=360
ROOT=Path(__file__).resolve().parents[1]


def ff(*args):
    return subprocess.check_output(['ffmpeg','-v','error','-nostdin','-y',*map(str,args)],timeout=180)


def soundtrack(path):
    rate=48000
    t=np.arange(TOTAL*1600)/rate
    y=np.zeros_like(t)
    # Original, phase-controlled 120 BPM score; real measured beat input.
    for i in range(24):
        a=i*24000;u=np.arange(min(24000,len(t)-a))/rate
        k=.21*np.sin(2*np.pi*(52*u+2.6*(1-np.exp(-u*25))))*np.exp(-u*17)
        f=(55,65.406,49,43.654)[(i//4)%4]
        pad=.07*(np.sin(2*np.pi*f*u)+.24*np.sin(4*np.pi*f*u))*np.minimum(1,u/.03)*np.minimum(1,(len(u)/rate-u)/.05)
        y[a:a+len(u)]+=k+pad
    stereo=np.column_stack((y,y*.94+.012*np.sin(2*np.pi*220*t)*np.sin(np.pi*t/12)**2))
    with wave.open(str(path),'wb') as w:
        w.setnchannels(2);w.setsampwidth(2);w.setframerate(rate)
        w.writeframes((np.clip(stereo,-.9,.9)*32767).astype('<i2').tobytes())
    return y[::3].astype(np.float32)


def stage_scene(variant):
    base=json.loads((ROOT/'cinematic_scenes/presets/crypt-overture.json').read_text())
    base['fps']=30;base['frames']=N;base['stage']['duration']=N/FPS
    d=base['stage'];d['camera'].update(yaw=(-35,15,55)[variant],orbit=(58,-42,35)[variant],
                                        distance=(8.8,7.6,8.3)[variant],pitch=(16,22,12)[variant])
    palettes=[('#36ff17','#14181a','#353b3c'),('#bf8d46','#1c1513','#777d84'),('#b4d3ff','#111823','#405779')]
    for i,o in enumerate(d['objects']):
        if i<4:o['color']=palettes[variant][min(i,2)]
    d['light'].update(azimuth=(42,-65,78)[variant],power=(7.,9.,5.5)[variant],ambient=(.7,.45,.6)[variant])
    return base


def shader_scene():
    values=[dict(camera=.55,angle=.12,motion=.7,exposure=.85,light=.65,atmosphere=.9),
            dict(camera=1.45,angle=.72,motion=1.4,exposure=1.1,light=1.3,atmosphere=1.4)]
    return {'schema':1,'template':'chamber','frames':N,'fps':30,
            'keys':[dict(frame=f,ease='smooth',**v) for f,v in zip((0,N-1),values)]}


def asset(path,duration,video=True,audio=False):
    return {'path':Path(path),'duration':float(duration),'has_video':video,'has_audio':audio,'music':audio and not video}


def verify_movie(path,frames,dimensions):
    j=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-of','json',str(path)],timeout=90))
    v=next(s for s in j['streams'] if s['codec_type']=='video')
    assert (v['width'],v['height'],int(v['nb_read_frames']))==(*dimensions,frames)
    assert v['avg_frame_rate']=='30/1' and abs(float(v['duration'])-frames/FPS)<.002
    return {'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'frames':frames,'width':v['width'],'height':v['height'],'seconds':frames/FPS}


def put(state,assets,layer):
    return seq.apply(state,{'op':'put','layer':layer},assets)


def film(assets,out,order,name,*,effects=True):
    s=seq.initial(assets)
    edits=[{'asset':k,'at':i*N,'length':N,'offset':0} for i,k in enumerate(order)]
    s=seq.apply(s,{'op':'assemble-picture','edits':edits},assets)
    s=put(s,assets,{'id':'score','kind':'music','at':0,'length':TOTAL,'asset':'score','offset':0,'gain':.85,'fade_in':12,'fade_out':24,'duck':False})
    for i in (1,2,3):
        s=seq.apply(s,{'op':'transition','kind':'dip','at':i*N,'half':5},assets)
    # Camera and finishing on the same source, protected and bounded.
    if effects:
        s=put(s,assets,{'id':'camera-fx','kind':'visual','at':N,'length':N,'asset':order[1],'offset':0,'fade':0,
               'camera':[dict(frame=0,zoom=1.,x=.5,y=.5,ease='smooth'),dict(frame=N-1,zoom=1.16,x=.54,y=.47,ease='smooth')],
               'effects':[dict(frame=0,glow=0.,chromatic=0.),dict(frame=N-1,glow=.16,chromatic=.035)]})
    s=put(s,assets,{'id':'opening','kind':'title','at':0,'length':75,'fade_in':12,'fade_out':18,
                  'title':dict(text=name,x=.5,y=.16,size=.075,color='ivory',style='sans')})
    s=put(s,assets,{'id':'closing','kind':'title','at':TOTAL-75,'length':75,'fade_in':12,'fade_out':15,
                  'title':dict(text='SKELL MOTION',x=.5,y=.82,size=.05,color='gold',style='sans')})
    s=put(s,assets,{'id':'impact','kind':'sfx','at':N*2,'length':12,'effect':'impact','gain':.11})
    words=[dict(start=3.3,end=3.9,text='FORM'),dict(start=3.9,end=4.5,text='AND'),dict(start=4.5,end=5.2,text='SIGNAL'),
           dict(start=6.5,end=7.2,text='MOTION'),dict(start=7.2,end=8.,text='IN'),dict(start=8.,end=8.7,text='SPACE')]
    ass=captions.build(words,TOTAL,*SIZE,'word-highlight')
    result=renderer.render(s,assets,out,width=SIZE[0],height=SIZE[1],caption_ass=ass,encoder='cpu')
    assert result['review']['frames']==TOTAL and result['review']['presentation_clock_verified']
    review=deep.review(out,TOTAL)
    assert review['decoded_frames']==TOTAL and review['integrated_lufs'] is not None
    return {**verify_movie(out,TOTAL,SIZE),'render':result,'review':review}


def studio_takes(folder,work):
    # Optional product film uses genuine captured UI, not fake live controls.
    names=['playlist','piano','mixer','playlist-with-rack']
    results=[]
    for i,name in enumerate(names):
        source=folder/(name+'-1920x1080.png')
        if not source.is_file():raise ValueError('Missing native Studio capture: '+source.name)
        im=Image.open(source).convert('RGB')
        assert im.size==(1920,1080)
        target=work/f'ui-{i}.mp4'
        ff('-loop','1','-framerate','30','-i',source,'-vf','scale=640:360,setsar=1','-frames:v',N,'-an','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',target)
        results.append(target)
    return results


def main():
    p=argparse.ArgumentParser();p.add_argument('--backend',required=True,type=Path);p.add_argument('--out',required=True,type=Path);p.add_argument('--studio-captures',type=Path)
    args=p.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    manifest={'notice':'Real native Skell Motion rendering and timeline export. Original synthetic score, no neural generator or physical GPU inference.', 'takes':{},'films':{}}
    with tempfile.TemporaryDirectory(prefix='creative-qa-') as tmp:
        work=Path(tmp);score=work/'score.wav';samples=soundtrack(score)
        source=work/'source.mp4';ff('-f','lavfi','-i','color=black:s=640x360:r=30:d=12','-an','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',source)
        assets={'source':asset(source,12),'score':asset(score,12,False,True)}
        scenes=[stage_scene(i) for i in range(3)]+[shader_scene()]
        for i,scene in enumerate(scenes):
            key=f'take-{i}';path=out/(key+'.mp4')
            started=time.monotonic();info=scene_kit.render(scene,path,backend=args.backend,width=SIZE[0],height=SIZE[1])
            manifest['takes'][key]={**verify_movie(path,N,SIZE),'scene':info,'wall_seconds':round(time.monotonic()-started,3)}
            assets[key]=asset(path,3)
        # Real soundtrack analysis, no fabricated beat detection or semantic claim.
        planned=music.plan(samples,'abstract')
        assert planned['frames']==TOTAL and planned['shots'][0]['start']==0 and planned['shots'][-1]['end']==TOTAL
        assert all(a['end']==b['start'] for a,b in zip(planned['shots'],planned['shots'][1:]))
        manifest['music']={k:planned[k] for k in ('rhythm','sections','shots')}
        (out/'music-plan.json').write_text(json.dumps(manifest['music'],indent=2))
        for name,order,title in [
            ('crypt-overture',['take-0','take-3','take-1','take-2'],'CRYPT OVERTURE'),
            ('signal-ritual',['take-2','take-1','take-3','take-0'],'SIGNAL RITUAL')]:
            manifest['films'][name]=film(assets,out/(name+'.mp4'),order,title)
        if args.studio_captures:
            for i,path in enumerate(studio_takes(args.studio_captures,work)):assets[f'ui-{i}']=asset(path,3)
            manifest['films']['skell-studio-native']=film(assets,out/'skell-studio-native.mp4',[f'ui-{i}' for i in range(4)],'SKELL STUDIO',effects=False)
        # Production board with actual measured candidate footage, no auto approval.
        state=put(seq.initial(assets),assets,{'id':'score','kind':'music','at':0,'length':TOTAL,'asset':'score','gain':1.,'duck':False})
        b=board.mutate(board.new_board(),{'op':'save_plan','layer':'score','style':'abstract','shots':[
            dict(start=i*N,end=(i+1)*N,framing='wide',motion='flow') for i in range(4)]},state,assets)
        b=board.mutate(b,{'op':'reference','id':'look','kind':'look','name':'Emerald stage','asset':'take-0','frame':10},state,assets)
        b=board.mutate(b,{'op':'assign','shot':1,'references':['look']},state,assets)
        for k in ('take-0','take-1'):
            b=board.mutate(b,{'op':'take','shot':1,'asset':k,'offset':0},state,assets)
        review=board.review(b,state,assets,direction=True)
        assert not review['issues'] and b['shots'][0]['selected'] is None
        evidence=comparison.compare(b,assets,1,board.asset_version)
        (out/'take-comparison.jpg').write_bytes(evidence.pop('image'))
        manifest['board_review']=review;manifest['comparison']=evidence
    (out/'campaign-report.json').write_text(json.dumps(manifest,indent=2,allow_nan=False))
    print('CREATIVE_CAMPAIGN_OK',list(manifest['films']),flush=True)


if __name__=='__main__':main()
