"""Reuse the verified scratch-audio matcher to propose camera offsets.
No waveform stretching, picture retiming, stem separation or lip-sync inference.
"""
import math
from pathlib import Path
import subprocess
import numpy as np
import studio_mv_alignment as alignment
from studio_stem_direction import check_range, fingerprint
from studio_scratch_pcm import checked_pcm, covered_frames


def decode(asset, offset, frames, *, terminal_camera=False):
    version=fingerprint(asset);path=Path(asset['path']).resolve();rate=alignment.RATE
    try:
        # A seek to zero is unnecessary and can introduce decoder-dependent priming.
        seek=['-ss',f'{offset/30:.9f}'] if offset else []
        raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin',*seek,'-i',str(path),'-t',f'{frames/30:.9f}','-map','0:a:0','-vn','-ac','1','-ar',str(rate),'-f','f32le','-'],timeout=90)
    except (subprocess.SubprocessError,OSError) as exc:raise ValueError('Cannot decode scratch audio') from exc
    if fingerprint(asset)!=version:raise ValueError('Scratch audio changed during decode')
    return checked_pcm(raw,round(frames*rate/30),rate,terminal_camera=terminal_camera)


def unambiguous(reference,query,candidate):
    """Reject a competing occurrence hidden by the original feature-grid phase."""
    best=float(candidate['score']);runner=-1.;center=candidate['offset']
    for shift in range(0,alignment.HOP,alignment.HOP//4):
        features=alignment.features(reference[shift:]);curve=alignment.score_curve(features,query)
        if not len(curve):continue
        times=(np.arange(len(curve))*alignment.HOP+shift)/alignment.RATE
        near=np.abs(times-center)<=.32
        if near.any():best=max(best,float(curve[near].max()))
        if (~near).any():runner=max(runner,float(curve[~near].max()))
    return math.isfinite(best) and math.isfinite(runner) and best-runner>=.12


def align_multiphase(reference, query):
    # Preserve the existing score, margin and split-window requirements while
    # searching four feature phases. AAC/resampler phase varies by platform.
    candidates=[]
    for shift in range(0,alignment.HOP,alignment.HOP//4):
        c=alignment.align(alignment.features(reference[shift:]),query)
        if c is not None:
            c={**c,'offset':c['offset']+shift/alignment.RATE}
            candidates.append(c)
    if not candidates:return None
    best=max(candidates,key=lambda c:(c['score'],c['margin']))
    if any(abs(c['offset']-best['offset'])>.32 for c in candidates):return None
    return best if unambiguous(reference,query,best) else None


def suggest(state,assets,mix_layer,cameras,*,cancel=lambda:None,progress=lambda n:None):
    tracks=[x for x in state['layers'] if x['id']==mix_layer and x['kind'] in ('music','stem') and x['gain']>0]
    if len(tracks)!=1:raise ValueError('Choose an audible reference mix')
    mix=tracks[0];n=mix['length']
    if not 180<=n<=14400:raise ValueError('Scratch synchronization needs a 6-second to 8-minute mix excerpt')
    if not isinstance(cameras,list) or not 1<=len(cameras)<=6 or any(not isinstance(x,str) for x in cameras) or len(set(cameras))!=len(cameras):raise ValueError('Choose distinct camera sources')
    a=check_range(assets,mix['asset'],'has_audio',mix['offset'],n);version=fingerprint(a)
    cancel();query=alignment.features(decode(a,mix['offset'],n));out=[]
    progress(10)
    for i,key in enumerate(cameras):
        cancel()
        row={'camera':key,'offset':None}
        try:
            cam=assets[key]
            if key=='source' or not cam.get('has_video') or not cam.get('has_audio') or cam.get('scene_direction') or cam.get('music'):raise ValueError('Camera needs recorded scratch audio')
            camera_version=fingerprint(cam);clock=alignment.media_clock(Path(cam['path']).resolve())
            if clock is None:raise ValueError('Camera audio/video clock not supported')
            total=math.floor(clock*30+1e-7);lo,hi=cam.get('approved_range',(0,total));hi=min(hi,total)
            if not 0<=lo<hi or hi-lo<n:raise ValueError('Camera lacks approved full mix coverage')
            reference=decode(cam,lo,hi-lo,terminal_camera=hi==total)
            # Never approve a source interval extending beyond the decoded audio.
            hi=min(hi,lo+covered_frames(reference,alignment.RATE))
            if hi-lo<n:raise ValueError('Decoded camera audio lacks full mix coverage')
            candidate=align_multiphase(reference,query)
            if candidate is None:raise ValueError('Scratch match ambiguous or weak')
            offset=lo+round(candidate['offset']*30)
            if offset<lo or offset+n>hi:raise ValueError('Aligned excerpt exceeds camera range')
            check_range(assets,key,'has_video',offset,n)
            if fingerprint(cam)!=camera_version:raise ValueError('Camera changed during match')
            row.update(offset=offset,score=candidate['score'],margin=candidate['margin'],resolution_ms=round(candidate['resolution']*1000,2),version=camera_version)
        except (ValueError,KeyError,OSError) as exc:row['reason']=str(exc)[:200]
        out.append(row);cancel();progress(round(10+90*(i+1)/len(cameras)))
    if fingerprint(a)!=version:raise ValueError('Mix changed during scratch alignment')
    return {'mix_layer':mix_layer,'frames':n,'mix_asset':mix['asset'],'mix_version':version,'results':out,'notice':'Estimated from matching recorded scratch audio; not visual lip-sync or drift correction. Review offsets before editing.'}
