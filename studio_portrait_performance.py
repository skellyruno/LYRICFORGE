"""Frame-exact portrait performance from a pinned board reference and saved audio layer."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import wave
import studio_cinematic_board as board
import studio_talkinghead as talkinghead
from studio_media_probe import stamp


def configured_port():
    raw=os.environ.get('SKELL_TALKINGHEAD_PORT','')
    return int(raw) if raw.isascii() and raw.isdigit() and len(raw)<=5 and 1<=int(raw)<=65535 else None


def plan(state,assets,saved,shot_id,reference_id,layer_id):
    if board.review(saved,state,assets)['issues']:raise ValueError('Production board needs review')
    shot=board.shot_by_id(saved,shot_id);n=shot['end']-shot['start']
    if not 24<=n<=180 or len(shot['takes'])>=8:raise ValueError('Choose a 0.8–6 second shot with a free take slot')
    ref=next((r for r in saved['references'] if r['id']==reference_id and r['kind']=='character' and r['id'] in shot['references']),None)
    if ref is None:raise ValueError('Choose an assigned character portrait')
    rows=[r for r in state['layers'] if r['id']==layer_id and r['kind'] in ('music','stem') and r['gain']>0]
    if len(rows)!=1:raise ValueError('Choose an audible saved vocal layer')
    layer=rows[0];track=saved['soundtrack'];at=track['at']+shot['start'];delta=at-layer['at']
    if delta<0 or delta+n>layer['length']:raise ValueError('Vocal layer must cover the entire shot')
    audio=assets[layer['asset']];off=layer['offset']+delta;lo,hi=audio.get('approved_range',(0,math.floor(audio['duration']*30+1e-7)))
    if not audio.get('has_audio') or not lo<=off or off+n>hi:raise ValueError('Vocal excerpt outside approved media range')
    if board.asset_version(assets,ref['asset'],ref['offset'],1)!=ref['version']:raise ValueError('Character reference changed')
    picture=Path(assets[ref['asset']]['path']);voice=Path(audio['path'])
    return {'shot':shot_id,'frames':n,'at':at,'reference':reference_id,'reference_version':ref['version'],'picture':picture,'picture_frame':ref['offset'],'picture_stamp':stamp(picture),'audio':voice,'audio_asset':layer['asset'],'audio_layer':layer_id,'audio_offset':off,'audio_stamp':stamp(voice)}


def unchanged(p):
    if stamp(p['picture'])!=p['picture_stamp'] or stamp(p['audio'])!=p['audio_stamp']:raise ValueError('Performance source changed during rendering')


def prepare(p,folder):
    unchanged(p);folder=Path(folder);face=folder/'portrait.png';audio=folder/'vocal.wav'
    subprocess.run(['ffmpeg','-v','error','-nostdin','-ss',f"{p['picture_frame']/30:.9f}",'-i',str(p['picture']),'-frames:v','1','-an','-vf','scale=768:768:force_original_aspect_ratio=decrease,setsar=1','-threads','1',str(face)],check=True,timeout=30)
    samples=p['frames']*1600
    subprocess.run(['ffmpeg','-v','error','-nostdin','-ss',f"{p['audio_offset']/30:.9f}",'-i',str(p['audio']),'-map','0:a:0','-vn','-af',f'aresample=48000,atrim=end_sample={samples}','-t',f"{p['frames']/30:.9f}",'-ac','1','-ar','48000','-c:a','pcm_s16le',str(audio)],check=True,timeout=30)
    with wave.open(str(audio),'rb') as w:
        if w.getnframes()!=samples or w.getframerate()!=48000:raise ValueError('Decoded vocal excerpt does not cover exact shot clock')
    unchanged(p);return face,audio


def render(p,folder,*,port,layout,emotion,head_motion,gestures,cancel=lambda:None,progress=lambda n:None):
    cancel();progress(5);face,audio=prepare(p,folder);cancel();progress(15)
    target=Path(folder)/'take.mp4'
    result=talkinghead.render(face,audio,target,port=port,frames=p['frames'],layout=layout,emotion=emotion,head_motion=head_motion,gestures=gestures,cancel=cancel)
    unchanged(p);cancel();progress(92)
    result.update(template='talkinghead-portrait',reference=p['reference'],reference_version=p['reference_version'],audio_asset=p['audio_asset'],audio_layer=p['audio_layer'],audio_offset=p['audio_offset'],timeline_start=p['at'],source_version=hashlib.sha256(json.dumps(p['audio_stamp']).encode()).hexdigest(),validation='provider clock and source provenance; facial synchronization not measured')
    return target,result
