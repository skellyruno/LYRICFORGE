"""Stem-driven synchronized camera planning (30 fps), inspired by StemSync.
Analysis-only stems are not added to the audible mix. No implicit loops or retiming.
"""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import numpy as np
import studio_cinematic_music as music

FPS=30
RATE=16000
MAX_FRAMES=18000


def integer(v,lo,hi):
    if type(v) is not int or not lo<=v<=hi:raise ValueError('Invalid stem synchronization frame range')
    return v


def fingerprint(asset):
    p=Path(asset['path'])
    if p.is_symlink() or not p.is_file():raise ValueError('Missing synchronized media')
    s=p.stat()
    return hashlib.sha256(json.dumps([str(p.resolve()),s.st_size,s.st_mtime_ns,s.st_ino]).encode()).hexdigest()


def check_range(assets,key,kind,offset,n):
    if not isinstance(key,str) or key not in assets or not assets[key].get(kind):raise ValueError('Missing compatible synchronization asset')
    a=assets[key];length=math.floor(float(a['duration'])*FPS+1e-7)
    integer(offset,0,length-n)
    lo,hi=a.get('approved_range',(0,length))
    if not lo<=offset<=hi-n:raise ValueError('Synchronized source exceeds reviewed range')
    return a


def decode(asset,offset,n):
    before=fingerprint(asset);p=Path(asset['path']).resolve()
    try:raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',f'{offset/FPS:.9f}','-i',str(p),'-t',f'{n/FPS:.9f}','-map','0:a:0','-vn','-ac','1','-ar',str(RATE),'-f','f32le','-'],timeout=90)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:raise ValueError('Cannot decode synchronized audio') from exc
    if fingerprint(asset)!=before:raise ValueError('Synchronized media changed during decode')
    x=np.frombuffer(raw,dtype='<f4');expected=round(n*RATE/FPS)
    if abs(len(x)-expected)>320 or not np.isfinite(x).all() or (len(x) and np.max(np.abs(x))>16):raise ValueError('Invalid or incomplete synchronized audio')
    return np.pad(x[:expected],(0,max(0,expected-len(x))))


def activity(x,n):
    # Centered 150 ms RMS on the common frame clock; normalize dynamics per stem.
    if x.ndim!=1 or len(x)!=round(n*RATE/FPS) or not np.isfinite(x).all():raise ValueError('Invalid stem PCM clock')
    prefix=np.r_[0.,np.cumsum(x.astype(np.float64)**2)];at=np.rint(np.arange(n)*RATE/FPS).astype(int)
    lo=np.maximum(0,at-1200);hi=np.minimum(len(x),at+1200)
    rms=np.sqrt(np.maximum(0,prefix[hi]-prefix[lo])/np.maximum(1,hi-lo))
    peak=float(np.percentile(rms,95));floor=max(.0001,peak*.035)
    if peak<floor:return np.zeros(n)
    return np.clip((rms-floor)/max(peak-floor,1e-9),0,1)


def schedule(beat_frames,envelopes,min_beats=4,max_pieces=90):
    """Select cameras by normalized activity at measured beat boundaries only.
    Silence keeps the current camera; hysteresis suppresses near-tied switching.
    """
    a=np.asarray(envelopes,dtype=float)
    if a.ndim!=2 or not 2<=len(a)<=6 or not 1<=a.shape[1]<=MAX_FRAMES or not np.isfinite(a).all() or np.min(a)<0 or np.max(a)>1:raise ValueError('Invalid stem activity')
    integer(min_beats,1,16);integer(max_pieces,1,96);n=a.shape[1]
    beats=sorted({f for f in beat_frames if type(f) is int and 0<f<n})
    # Longer songs need longer holds, not unbounded numbers of base pieces.
    step=max(min_beats,math.ceil((len(beats)+1)/max_pieces))
    anchors=[0]+beats[step-1::step]+[n]
    if len(anchors)>2 and n-anchors[-2]<24:anchors.pop(-2)
    result=[];current=0
    for start,end in zip(anchors,anchors[1:]):
        scores=a[:,start:end].mean(axis=1);best=int(np.argmax(scores))
        if not result or (scores[best]>.08 and scores[best]>scores[current]+.12):current=best
        if result and result[-1]['pair']==current:result[-1]['end']=end
        else:result.append({'start':start,'end':end,'pair':current})
    return result


def plan(state,assets,mix_layer,pairs,min_beats=4):
    matches=[x for x in state['layers'] if x['id']==mix_layer and x['kind'] in ('music','stem') and x['gain']>0]
    if len(matches)!=1:raise ValueError('Choose a saved audible reference mix')
    mix=matches[0];n=integer(mix['length'],1,MAX_FRAMES)
    if mix['at']+n>state['base']['frames']:raise ValueError('Mix extends beyond the timeline')
    if not isinstance(pairs,list) or not 2<=len(pairs)<=6:raise ValueError('Choose two to six synchronized stem/camera pairs')
    seen=set();versions={};activity_rows=[];clean=[]
    def capture(key,kind,off):
        a=check_range(assets,key,kind,off,n);v=fingerprint(a)
        if key in versions and versions[key]!=v:raise ValueError('Synchronized asset changed')
        versions[key]=v;return a
    main=capture(mix['asset'],'has_audio',mix['offset']);x=decode(main,mix['offset'],n)
    _,flux=music.features(x);rhythm=music.rhythm(flux)
    if len(rhythm['beats'])<2:raise ValueError('No reliable beat grid; use manual editing for this excerpt')
    for p in pairs:
        if not isinstance(p,dict) or set(p)!={'stem','stem_offset','camera','camera_offset'}:raise ValueError('Invalid synchronized pair')
        stem=p['stem'];cam=p['camera']
        if not isinstance(stem,str) or stem in seen or stem==mix['asset']:raise ValueError('Use distinct analysis-only stems, not the full mix')
        seen.add(stem);a=capture(stem,'has_audio',p['stem_offset']);v=capture(cam,'has_video',p['camera_offset'])
        if cam=='source' or v.get('scene_direction') or v.get('music'):raise ValueError('Choose an uploaded synchronized camera, not a directed take')
        activity_rows.append(activity(decode(a,p['stem_offset'],n),n));clean.append(dict(p))
    if max(float(row.max()) for row in activity_rows)<.08:raise ValueError('Analysis stems are silent')
    rows=schedule(rhythm['beats'],activity_rows,min_beats)
    edits=[]
    for row in rows:
        p=clean[row['pair']];length=row['end']-row['start']
        edits.append({'asset':p['camera'],'at':mix['at']+row['start'],'length':length,'offset':p['camera_offset']+row['start']})
        row.update(stem=p['stem'],camera=p['camera'],source_start=p['camera_offset']+row['start'])
    if any(fingerprint(assets[k])!=v for k,v in versions.items()):raise ValueError('Synchronized media changed during planning')
    return {'fps':FPS,'frames':n,'timeline_start':mix['at'],'rhythm':rhythm,'shots':rows,'pairs':clean,'action':{'op':'stem-assembly','edits':edits,'versions':versions},'notice':'Owner-aligned stems and camera offsets; beat timing is estimated. No lip-sync inference, looping or audio mixing.'}


def verify_versions(assets,versions,edits):
    if not isinstance(versions,dict) or not 1<=len(versions)<=13 or any(not isinstance(k,str) or k not in assets or not isinstance(v,str) or fingerprint(assets[k])!=v for k,v in versions.items()):raise ValueError('Synchronized media changed; plan again')
    if any(e.get('asset') not in versions for e in edits):raise ValueError('Missing synchronized media version')
