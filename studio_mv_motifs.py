"""Bounded appearance-recurrence candidates, not object recognition."""
import numpy as np

RATE=2
W,H=160,90

def descriptor(frame):
    import cv2 as cv
    im=cv.resize(frame,(W,H),interpolation=cv.INTER_AREA)
    gray=cv.cvtColor(im,cv.COLOR_BGR2GRAY).astype(np.float32)
    # Ignore blank bookends and near-featureless darkness, not all dark shots.
    if np.percentile(gray,99)<28 or np.std(gray)<7:return None
    small=cv.resize(gray,(24,14),interpolation=cv.INTER_AREA)
    small=(small-small.mean())/max(1.,small.std())
    edge=cv.resize(np.abs(cv.Laplacian(gray,cv.CV_32F)),(24,14),interpolation=cv.INTER_AREA)
    edge=(edge-edge.mean())/max(1.,edge.std())
    chroma=cv.resize(im.astype(np.float32),(8,5),interpolation=cv.INTER_AREA)
    chroma=chroma/(np.maximum(chroma.sum(axis=2,keepdims=True),30.))
    chroma=chroma-chroma.mean(axis=(0,1),keepdims=True)
    def unit(v):
        v=v.ravel();return v/max(1e-6,float(np.linalg.norm(v)))
    return np.r_[unit(small)*np.sqrt(.65),unit(edge)*np.sqrt(.25),unit(chroma)*np.sqrt(.1)].astype(np.float32)

def find_recurrences(rows,limit=12):
    """Rows are (seconds, descriptor) on a monotonic 2Hz source clock."""
    limit=max(0,min(int(limit),24))
    if not limit:return []
    if len(rows)>RATE*480+1:raise ValueError("Recurrence analysis exceeds the source limit")
    usable=[(float(t),v) for t,v in rows if v is not None]
    if len(usable)<6:return []
    times=np.asarray([t for t,v in usable]);x=np.stack([v for t,v in usable]);scores=x@x.T
    i,j=np.where(np.triu(scores>=.83,1)&(times[None,:]-times[:,None]>=6.))
    ranked=sorted(zip(i,j),key=lambda p:(-float(scores[p[0],p[1]]),int(p[0]),int(p[1])))
    out=[]
    for a,b in ranked:
        ta,tb=times[a],times[b]
        if any(abs(ta-r['first'])<3 and abs(tb-r['repeat'])<3 for r in out):continue
        # A continuous unchanged shot is not a recurring motif. Require a
        # dissimilar intervening observation at least 2s away from both ends.
        between=(times>=ta+2)&(times<=tb-2)
        if np.count_nonzero(between&(scores[a]<.42)&(scores[b]<.42))<3:continue
        out.append(dict(first=round(float(ta),3),repeat=round(float(tb),3),similarity=round(float(scores[a,b]),4),kind='appearance_recurrence'))
        if len(out)>=limit:break
    return out

def observe(path,seconds,cancel=lambda:None):
    import subprocess
    seconds=min(480.,max(0.,float(seconds)))
    if seconds<=0:return []
    cmd=['ffmpeg','-v','error','-nostdin','-threads','2','-i',str(path),'-an','-t',str(seconds),'-vf',f'fps={RATE},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,format=bgr24','-threads','1','-f','rawvideo','pipe:1']
    cancel();r=subprocess.run(cmd,capture_output=True,timeout=150);cancel()
    if r.returncode or len(r.stdout)%(W*H*3):raise RuntimeError('Could not analyze visual recurrence')
    frames=np.frombuffer(r.stdout,np.uint8).reshape(-1,H,W,3)
    rows=[]
    for i,f in enumerate(frames):
        if i%40==0:cancel()
        rows.append((i/RATE,descriptor(f)))
    return find_recurrences(rows)


def protect_recurrences(segments,sources):
    """Keep a repeated composition intact; never change the source or song clock."""
    count=0
    for segment in segments:
        start=segment['start'];end=start+segment['length']-segment['hold']
        pairs=sources[segment['source']].get('motifs',[])
        if any(start<=pair[k]<end for pair in pairs for k in ('first','repeat')):
            segment['performance']='hold';segment['flash']=False
            segment['motif_protected']=True;count+=1
    return count
