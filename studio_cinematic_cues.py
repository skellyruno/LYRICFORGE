"""Bounded music-onset review. No media paths or expressions from clients.
Cue times are hypotheses from the decoded track, not guaranteed beats or phrases.
All reported times use the native 30 fps sequence clock.
"""
from pathlib import Path
import math, subprocess
import numpy as np

RATE=16000
HOP=160
WINDOW=640
MAX_SECONDS=180

def analyze(path,offset=0.,seconds=60.):
    if not all(type(v) in (int,float) and math.isfinite(v) for v in (offset,seconds)) or not 0<=offset<=1800 or not 0<seconds<=MAX_SECONDS:raise ValueError('Invalid cue analysis range')
    path=Path(path).resolve(strict=True)
    cmd=['ffmpeg','-v','error','-nostdin','-ss',f'{offset:.9f}','-i',str(path),'-t',f'{seconds:.9f}','-map','0:a:0','-vn','-ac','1','-ar',str(RATE),'-f','f32le','-']
    try:raw=subprocess.check_output(cmd,timeout=45)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:raise ValueError('Unable to analyze soundtrack') from exc
    x=np.frombuffer(raw,dtype='<f4');return detect(x)

def detect(x):
    x=np.asarray(x,dtype=np.float32)
    if x.ndim!=1 or len(x)>RATE*MAX_SECONDS or not np.isfinite(x).all():raise ValueError('Invalid analysis audio')
    if len(x)<WINDOW*2 or np.max(np.abs(x))<1e-5:return []
    # Centered Hann windows; positive log spectral flux across bass/mid/high bands.
    frames=np.lib.stride_tricks.sliding_window_view(np.pad(x,(WINDOW//2,WINDOW//2)),WINDOW)[::HOP]
    mag=np.abs(np.fft.rfft(frames*np.hanning(WINDOW),axis=1));spec=np.log1p(mag*2.)
    delta=np.maximum(np.diff(spec,axis=0,prepend=spec[:1]),0)
    flux=delta[:,1:12].mean(axis=1)*.45+delta[:,12:80].mean(axis=1)*.35+delta[:,80:].mean(axis=1)*.20
    # Adaptive threshold on 0.8 s neighborhood and minimum absolute activity.
    floor=np.median(flux);mad=np.median(np.abs(flux-floor));threshold=max(.008,float(floor+2.8*mad))
    peak=float(np.percentile(flux,99.5));scale=max(peak,threshold)
    candidates=[]
    for i in range(2,len(flux)-2):
        if flux[i]<threshold or flux[i]<max(flux[i-2:i+3]):continue
        local=flux[max(0,i-40):min(len(flux),i+41)]
        if flux[i]<max(threshold,float(np.median(local))*2.0):continue
        strength=float(np.clip(flux[i]/scale,0,1));candidates.append((i,strength))
    # Suppress near-duplicate peaks within 130 ms, then chronological output.
    chosen=[]
    for i,strength in sorted(candidates,key=lambda p:(-p[1],p[0])):
        if any(abs(i-j)<13 for j,_ in chosen):continue
        chosen.append((i,strength))
        if len(chosen)>=720:break
    return [{'frame':round(i*HOP/RATE*30),'strength':round(s,4)} for i,s in sorted(chosen)]

def review(cuts,cues,total,*,radius=8,min_shot=15,protected=()):
    """Global, order-preserving proposal. Exact locked cuts never move.
    Protect both endpoints and every cut within a protected interval. Does not mutate media.
    """
    if type(total) is not int or total<1 or total>54000 or type(radius) is not int or not 0<=radius<=15 or type(min_shot) is not int or min_shot<1:raise ValueError('Invalid timeline clock')
    if len(cuts)>96 or any(type(c) is not int for c in cuts) or list(cuts)!=sorted(set(cuts)) or any(not 0<c<total for c in cuts):raise ValueError('Invalid cut list')
    if any(type(a) is not int or type(b) is not int or not 0<=a<=b<=total for a,b in protected):raise ValueError('Invalid protected range')
    weights={}
    for cue in cues:
        f=cue['frame'];s=cue['strength']
        if type(f) is not int or not 0<=f<=total or type(s) not in (int,float) or not math.isfinite(s) or not 0<=s<=1:raise ValueError('Invalid cue')
        weights[f]=max(weights.get(f,0.),s)
    old=[0,*cuts,total];table={0:(0.,[])}
    for idx,c in enumerate(cuts,1):
        lock=any(a<=c<=b for a,b in protected)
        # Do not cross protected regions even when the original cut lies outside them.
        opts={c} if lock else {c,*[f for f in weights if abs(f-c)<=radius and not any(min(c,f)<=b and max(c,f)>=a for a,b in protected)]}
        next_table={};gap=min(min_shot,old[idx]-old[idx-1]);remaining=min(min_shot,old[idx+1]-old[idx]);
        for f in sorted(opts):
            if f<1 or f+remaining>total:continue
            choices=[(val+weights.get(f,0.)-.06*abs(f-c),path+[f]) for prev,(val,path) in table.items() if f-prev>=gap]
            if choices:next_table[f]=max(choices,key=lambda p:(p[0],tuple(-abs(v-o) for v,o in zip(p[1],cuts))))
        table=next_table
    if not table:raise ValueError('No safe timing proposal')
    _,chosen=max(table.values(),key=lambda p:(p[0],tuple(-abs(v-o) for v,o in zip(p[1],cuts))))
    return [{'original_frame':a,'suggested_frame':b,'delta_frames':b-a,'strength':weights.get(b,0.),'locked':any(l<=a<=r for l,r in protected)} for a,b in zip(cuts,chosen)]

def sequence_review(state,assets,layer_id):
    layers=[x for x in state['layers'] if x['id']==layer_id and x['kind'] in ('music','stem')]
    if len(layers)!=1:raise ValueError('Select a music or audio stem layer')
    x=layers[0];total=state['base']['frames'];seconds=min(x['length']/30,MAX_SECONDS)
    if x['gain']==0:raise ValueError('Selected soundtrack layer is muted')
    cues=[{**c,'frame':c['frame']+x['at']} for c in analyze(assets[x['asset']]['path'],x['offset']/30,seconds) if c['frame']+x['at']<total]
    # Lock audible dialogue ranges; preserve title boundaries and existing camera work.
    pos=0;cuts=[];protected=[]
    for p in state['base']['pieces']:
        if p['audio']:protected.append((pos,pos+p['length']))
        pos+=p['length'];cuts.append(pos)
    for l in state['layers']:
        if l['kind'] not in ('music','stem'):protected.append((l['at'],l['at']+l['length']))
    protected.extend((t['at'],t['at']) for t in state['transitions'])
    return {'clock_fps':30,'cues':cues,'suggestions':review(cuts[:-1],cues,total,protected=protected),'analysis_seconds':seconds,'notice':'Review-only onset alignment; no edit applied. Dialogue, overlays and transitions remain protected.'}
