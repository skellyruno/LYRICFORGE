"""Conservative scratch-audio alignment; not visual mouth-shape recognition."""
import math
import numpy as np
RATE=11025
HOP=552
SIZE=1024

def features(samples):
    y=np.asarray(samples,dtype=np.float32)
    if y.ndim!=1 or len(y)>RATE*481 or not np.isfinite(y).all():raise ValueError('Invalid alignment audio')
    if len(y)<SIZE+HOP:return np.empty((0,5),np.float32)
    bins=np.fft.rfftfreq(SIZE,1/RATE);bands=((45,150),(150,350),(350,800),(800,1800),(1800,4900))
    out=[];win=np.hanning(SIZE).astype(np.float32)
    for i in range(0,len(y)-SIZE+1,256*HOP):
        idx=np.arange(i,min(len(y)-SIZE+1,i+256*HOP),HOP)
        spec=np.abs(np.fft.rfft(y[idx[:,None]+np.arange(SIZE)]*win,axis=1))**2
        out.append(np.stack([np.log(1e-7+spec[:,(bins>=a)&(bins<b)].mean(1)) for a,b in bands],axis=1))
    log=np.concatenate(out);return np.clip(np.diff(log,axis=0),-5,5).astype(np.float32)

def score_curve(reference,query):
    n=len(query);m=len(reference)
    if n<35 or m<n:return np.empty(0)
    fftlen=1<<(m+n-1).bit_length();scores=[]
    for x,y in zip(reference.T.astype(float),query.T.astype(float)):
        y=y-y.mean();yn=np.linalg.norm(y)
        if yn<.3:continue
        corr=np.fft.irfft(np.fft.rfft(x,fftlen)*np.fft.rfft(y[::-1],fftlen),fftlen)[n-1:m]
        sums=np.r_[0.,np.cumsum(x)];sq=np.r_[0.,np.cumsum(x*x)]
        var=np.maximum(0,sq[n:]-sq[:-n]-(sums[n:]-sums[:-n])**2/n)
        scores.append(corr/np.maximum(1e-9,yn*np.sqrt(var)))
    return np.mean(scores,axis=0) if len(scores)>=3 else np.empty(0)

def align(reference,query):
    if len(query)<100 or len(reference)<len(query):return None
    curve=score_curve(reference,query)
    if not len(curve):return None
    k=int(np.argmax(curve));peak=float(curve[k]);outside=np.ones(len(curve),bool);outside[max(0,k-6):k+7]=False
    runner=float(curve[outside].max()) if outside.any() else -1.
    if peak<.58 or peak-runner<.12:return None
    checks=[]
    for a,b in ((0,len(query)//2),(len(query)//2,len(query))):
        q=query[a:b];c=score_curve(reference,q)
        if not len(c):return None
        local=c[max(0,k+a-1):min(len(c),k+a+2)]
        if not len(local) or local.max()<.52:return None
        if abs(int(np.argmax(c))-(k+a))>1:return None
        checks.append(float(local.max()))
    return dict(offset=round(k*HOP/RATE,6),score=round(peak,4),margin=round(peak-runner,4),checks=[round(v,4) for v in checks],resolution=HOP/RATE)

def media_clock(path):
    """Reject streams whose starts or lengths cannot establish a common clock."""
    import subprocess,json
    try:
        r=subprocess.run(['ffprobe','-v','error','-show_entries','stream=codec_type,start_time,duration','-of','json',str(path)],capture_output=True,text=True,timeout=15)
        if r.returncode:return None
        streams=json.loads(r.stdout)['streams']
        a=next(x for x in streams if x['codec_type']=='audio');v=next(x for x in streams if x['codec_type']=='video')
        starts=[float(x['start_time']) for x in (a,v)];durations=[float(x['duration']) for x in (a,v)]
        if not all(map(math.isfinite,starts+durations)) or max(abs(x) for x in starts)>.033 or abs(starts[0]-starts[1])>.033:return None
        if min(durations)<6 or max(durations)>480:return None
        return min(durations)
    except (ValueError,OSError,KeyError,StopIteration,subprocess.TimeoutExpired):return None

def aligned_segments(cuts,sources,fps=30):
    """Select only verified clock-aligned ranges; split at coverage limits."""
    segments=[];passes={};previous=None;uses={}
    for cut in cuts:
        at=round(cut['start']*fps);end=round(cut['end']*fps)
        while at<end:
            eligible=[]
            for i,s in enumerate(sources):
                if s.get('alignment') is None:continue
                start=round(s['alignment']['offset']*fps);stop=start+math.floor(s.get('aligned_duration',s['duration'])*fps)
                if start<=at<stop:eligible.append((i,start,stop))
            if not eligible:raise ValueError(f'No verified synchronized footage at {at/fps:.2f}s; add a matching performance clip or use montage mode')
            i,start,stop=max(eligible,key=lambda v:(v[2]>=end,v[0]!=previous,-uses.get(v[0],0),v[2],-v[0]))
            finish=min(end,stop);key=(i,0);source_start=(at-start)/fps
            passes.setdefault(key,dict(key=key,source=i,path=sources[i]['path'],first=0.,clock_locked=True))
            segments.append(dict(source=i,**{'pass':key},start=source_start,length=(finish-at)/fps,hold=0.,clock_locked=True,flash=bool(cut.get('flash')) and at==round(cut['start']*fps),strong=bool(cut.get('strong')) and at==round(cut['start']*fps),direction_settings=cut.get('direction_settings'),song_start=at/fps))
            uses[i]=uses.get(i,0)+1;previous=i;at=finish
    return segments,list(passes.values())
