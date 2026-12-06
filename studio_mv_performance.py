"""Bounded source-clock motion evidence, not semantic gesture recognition."""
import math
import subprocess
import numpy as np

RATE=4
W,H=160,90


def observe(path,seconds,cancel=lambda:None):
    import cv2
    seconds=min(480.,max(0.,float(seconds)))
    if seconds<=0:return []
    count=math.ceil(seconds*RATE)
    # Decode once at a bounded rate; no per-frame random seeking.
    cmd=['ffmpeg','-v','error','-nostdin','-threads','2','-i',str(path),'-an','-t',str(seconds),'-vf',f'fps={RATE},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,format=gray','-frames:v',str(count),'-threads','1','-f','rawvideo','pipe:1']
    cancel()
    result=subprocess.run(cmd,capture_output=True,timeout=150)
    cancel()
    if result.returncode or len(result.stdout)%(W*H):raise RuntimeError('Could not analyze performance footage')
    frames=np.frombuffer(result.stdout,np.uint8).reshape(-1,H,W)
    rows=[];previous=None
    kernel=np.ones((3,3),np.uint8)
    for i,frame in enumerate(frames):
        if i%40==0:cancel()
        gray=cv2.GaussianBlur(frame,(5,5),0)
        if previous is not None:
            delta=cv2.absdiff(gray,previous)
            border=np.r_[delta[:10].ravel(),delta[-10:].ravel(),delta[:,:15].ravel(),delta[:,-15:].ravel()]
            threshold=max(5.,float(np.median(border))+5.)
            mask=cv2.morphologyEx((delta>threshold).astype(np.uint8),cv2.MORPH_OPEN,kernel)
            area=float(mask.mean());edge=float(np.mean(border>threshold));ys,xs=np.where(mask)
            span=float(np.ptp(xs)/W) if len(xs) else 0.
            valid=.005<=area<=.36 and edge<.07 and float(delta.mean())<23 and float(gray.mean())>=4.
            rows.append(dict(time=i/RATE,valid=bool(valid),area=area,span=span,edge=edge,luma=float(np.median(gray)),highlight=float(np.percentile(gray,90)),p99=float(np.percentile(gray,99))))
        previous=gray
    return rows


def decision(rows,start,length,*,accent):
    # Use evidence at the selected SOURCE interval, not the song timestamp.
    available=[r for r in rows if start<=r['time']<start+length]
    valid=[r for r in available if r['valid']]
    if len(valid)<2 or len(valid)<.45*len(available):return 'hold'
    area=float(np.median([r['area'] for r in valid]));span=float(np.median([r['span'] for r in valid]))
    if span>.36 or area>.09:return 'wide'
    if accent and .02<=area<=.09:return 'echo'
    return 'hold'


def synchronized_segments(cuts,source):
    """An explicit zero-offset mode: no reordering, skipped source time or looping."""
    if not cuts or cuts[0]['start']!=0:raise ValueError('Invalid synchronized timeline')
    if any(abs(a['end']-b['start'])>1e-6 for a,b in zip(cuts,cuts[1:])):raise ValueError('Noncontiguous synchronized timeline')
    if cuts[-1]['end']>float(source['duration'])+.001:raise ValueError('Synchronized footage must cover the song duration')
    key=(0,0);segments=[]
    for cut in cuts:
        segments.append(dict(source=0,**{'pass':key},start=cut['start'],length=cut['end']-cut['start'],hold=0.,clock_locked=True,flash=bool(cut.get('flash')),strong=bool(cut.get('strong')),direction_settings=cut.get('direction_settings')))
    return segments,[dict(key=key,source=0,path=source['path'],first=0.)]


def annotate(segments,sources,cuts):
    counts={'wide':0,'echo':0,'hold':0}
    for segment in segments:
        treatment=decision(sources[segment['source']].get('motion',[]),segment['start'],segment['length']-segment['hold'],accent=bool(segment.get('strong') or segment.get('flash')))
        segment['performance']=treatment;counts[treatment]+=1
    return counts

def lowlight_grade(rows):
    """Stable per-source decision; never lift a black frame or a bright silhouette."""
    usable=[r for r in rows if 'luma' in r and r.get('highlight',0)>=12]
    if len(usable)<8:return 'none'
    median=float(np.median([r['luma'] for r in usable]))
    highlight=float(np.median([r['highlight'] for r in usable]))
    return 'recover' if median<35 and 12<=highlight<80 else 'none'


def coalesce(segments):
    """Merge adjacent identical safe treatments on the locked picture clock."""
    out=[]
    for original in segments:
        row=dict(original);prev=out[-1] if out else None
        if prev and row.get('clock_locked') and prev.get('clock_locked') and row['source']==prev['source'] and row['performance']==prev['performance'] and row['performance'] in ('wide','hold') and row.get('tone')==prev.get('tone') and row.get('closing_hold',False)==prev.get('closing_hold',False) and row.get('direction_settings')==prev.get('direction_settings') and not row['flash'] and not prev['flash'] and abs(prev['start']+prev['length']-row['start'])<1e-6:
            prev['length']=(row['start']+row['length'])-prev['start']
        else:out.append(row)
    return out
