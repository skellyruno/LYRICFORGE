"""Local multiband attack cues and energy-boundary candidates, not lyric/stem recognition."""
import math
import numpy as np

def cues(samples,rate=11025):
    y=np.asarray(samples,dtype=np.float32)
    if y.ndim!=1 or len(y)>rate*480+rate or rate!=11025 or not np.isfinite(y).all():raise ValueError('Invalid music analysis audio')
    size,hop=512,128
    if len(y)<size:return []
    freqs=np.fft.rfftfreq(size,1/rate)
    bands=[(25,180),(180,2000),(2000,5000)]
    window=np.hanning(size).astype(np.float32)
    starts=np.arange(0,len(y)-size+1,hop)
    flux=[];prev=None
    for i in range(0,len(starts),512):
        frame=y[starts[i:i+512,None]+np.arange(size)]*window
        spec=np.log1p(np.abs(np.fft.rfft(frame,axis=1))*4)
        delta=np.maximum(0,np.diff(spec,axis=0,prepend=spec[:1] if prev is None else prev))
        prev=spec[-1:]
        flux.append(np.stack([delta[:,(freqs>=lo)&(freqs<hi)].mean(axis=1) for lo,hi in bands],axis=1))
    flux=np.concatenate(flux)
    scale=np.maximum(.015,np.percentile(flux,95,axis=0))
    norm=np.clip(flux/scale,0,3)
    score=norm@np.array([.45,.35,.20])
    # A short neighborhood contrast rejects sustained energy and noisy plateaus.
    span=min(17,len(score));base=np.convolve(score,np.ones(span)/span,mode='same');salience=np.maximum(0,score-base)
    threshold=max(.18,float(np.percentile(salience,88)))
    peaks=np.where((salience[1:-1]>=salience[:-2])&(salience[1:-1]>salience[2:])&(salience[1:-1]>=threshold))[0]+1
    selected=[];blocked=np.zeros(len(salience),dtype=bool)
    for i in sorted(peaks,key=lambda i:(-salience[i],i)):
        if blocked[i]:continue
        selected.append(int(i));blocked[max(0,i-7):min(len(blocked),i+8)]=True
        # Bound output and search work over a full song.
        if len(selected)>=3600:break
    if not selected:return []
    # Rank attacks by robust peak salience rather than saturating nearly all
    # of them at 1.0. Confidence is relative within this song, not a probability.
    high=max(threshold+.05,float(np.percentile(salience[selected],95)))
    return [{'time':round(float((i*hop+size/2)/rate),4),'strength':round(float(np.clip((salience[i]-threshold)/(high-threshold),0,1)),3),'band':('bass','mid','high')[int(np.argmax(norm[i]))]} for i in sorted(selected)]

def sections(analysis,duration,fps=30):
    bars=analysis.get('bars',[])
    total=round(duration*fps)
    period=60/max(1,analysis.get('bpm',120))
    width=min(8.,max(1.,8*period),duration*.25)
    boundaries=[round(width*fps),round((duration-width)*fps)]
    # Snap near bar boundaries, keeping intro/outro nonoverlapping.
    for i,target in enumerate(boundaries):
        candidates=[round(b['start']*fps) for b in bars if abs(b['start']*fps-target)<=fps*.75 and 0<b['start']*fps<total]
        if candidates:boundaries[i]=min(candidates,key=lambda v:abs(v-target))
        # Prefer an independently measured arrangement boundary near the
        # default bookend, never invent a verse/chorus label.
        changes=[c for c in analysis.get('phrase_candidates',[]) if abs(c['time']*fps-target)<=fps*1.5 and 0<c['time']*fps<total]
        if changes:boundaries[i]=round(max(changes,key=lambda c:c['strength']-.1*abs(c['time']*fps-target)/fps)['time']*fps)
    if not 0<boundaries[0]<boundaries[1]<total:return (total//4,total-total//4)
    return tuple(boundaries)

def energy_boundaries(analysis):
    bars=analysis.get('bars',[])
    out=[]
    for i in range(2,len(bars)-1):
        before=(bars[i-2]['energy']+bars[i-1]['energy'])/2
        after=(bars[i]['energy']+bars[i+1]['energy'])/2
        if abs(after-before)>=.20:out.append({'time':bars[i]['start'],'change':round(after-before,3)})
    return out

def phrase_candidates(samples,analysis,rate=11025):
    """Bar-aligned arrangement changes, not lyric or verse/chorus labels."""
    y=np.asarray(samples,dtype=np.float32)
    bars=analysis.get('bars',[])
    if len(bars)<5 or len(y)>rate*481 or not np.isfinite(y).all():return []
    bands=((25,180),(180,500),(500,2000),(2000,5000))
    freq=np.fft.rfftfreq(512,1/rate);win=np.hanning(512);features=[]
    for bar in bars:
        a,b=max(0,round(bar['start']*rate)),min(len(y),round(bar['end']*rate))
        if b-a<512:features.append(np.zeros(5));continue
        starts=np.arange(a,b-511,256)
        spec=np.abs(np.fft.rfft(y[starts[:,None]+np.arange(512)]*win,axis=1))**2
        power=np.array([spec[:,(freq>=lo)&(freq<hi)].mean() for lo,hi in bands])
        features.append(np.r_[np.log1p(100*np.sqrt(power/(power.sum()+1e-12))),np.log1p(100*np.sqrt(np.mean(y[a:b]**2)))])
    f=np.asarray(features);spread=np.maximum(.25,np.percentile(f,90,axis=0)-np.percentile(f,10,axis=0));f=f/spread
    score=np.zeros(len(f))
    for i in range(2,len(f)-1):score[i]=np.linalg.norm(f[i:i+2].mean(0)-f[i-2:i].mean(0))/np.sqrt(f.shape[1])
    threshold=max(.28,float(np.percentile(score,80)));chosen=[]
    for i in sorted(range(2,len(f)-1),key=lambda i:(-score[i],i)):
        if score[i]<threshold or any(abs(i-j)<2 for j in chosen):continue
        chosen.append(i)
    return [{'time':bars[i]['start'],'strength':round(float(score[i]),3),'kind':'arrangement_change'} for i in sorted(chosen)]
