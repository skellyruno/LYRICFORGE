"""Bounded, decoded visual palette evidence for Analog Ritual cutaway ranking.
Palette/texture similarity only; never identity, semantic location or shot quality.
"""
from functools import lru_cache
import subprocess
import numpy as np
from studio_media_probe import stamp


def signature(rgb):
    rgb=np.asarray(rgb,dtype=np.uint8);g=rgb.astype(np.float32)/255
    luma=g@np.array([.2126,.7152,.0722],np.float32)
    rows=np.flatnonzero((luma>.035).mean(axis=1)>.18)
    if len(rows)<8:return None
    active=g[rows[0]:rows[-1]+1];lum=luma[rows[0]:rows[-1]+1]
    pixels=active[lum>.035]
    if len(pixels)<100:return None
    # Joint coarse RGB histogram preserves green/blue vs amber distribution.
    # Soft trilinear bins prevent small exposure or codec differences from
    # turning near-identical colors into unrelated discrete buckets.
    pos=pixels*5;lo=np.floor(pos).astype(np.int32);frac=pos-lo;hist=np.zeros(216,np.float64)
    for i in (0,1):
        for j in (0,1):
            for k in (0,1):
                q=np.minimum(5,lo+np.array([i,j,k]));weights=np.prod(np.where([i,j,k],frac,1-frac),axis=1)
                hist+=np.bincount(q[:,0]*36+q[:,1]*6+q[:,2],weights=weights,minlength=216)
    hist=(hist/hist.sum()).astype(np.float32);texture=float(np.abs(np.diff(lum,axis=1)).mean()+np.abs(np.diff(lum,axis=0)).mean())
    return np.sqrt(hist),float(lum.mean()),texture


@lru_cache(maxsize=64)
def _samples(version,offset,length):
    raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-threads','1','-ss',f'{offset/30:.9f}',
        '-i',version[0],'-t',f'{length/30:.9f}','-map','0:v:0','-an','-vf',
        'fps=2,scale=96:54:force_original_aspect_ratio=decrease,pad=96:54:(ow-iw)/2:(oh-ih)/2',
        '-frames:v','12','-pix_fmt','rgb24','-threads','1','-f','rawvideo','-'],timeout=12)
    if len(raw)%(96*54*3) or len(raw)>12*96*54*3:raise ValueError('Invalid palette sample coverage')
    return tuple(s for frame in np.frombuffer(raw,np.uint8).reshape(-1,54,96,3) if (s:=signature(frame)) is not None)


def samples(asset,offset,length):
    if not 0<=offset or not 15<=length<=180:return ()
    try:
        version=stamp(asset['path']);result=_samples(version,offset,length)
        if stamp(asset['path'])!=version:return ()
        return result
    except (ValueError,OSError,KeyError,subprocess.SubprocessError):return ()


def compare(a,b):
    if not a or not b:return None
    def score(x,y):
        color=float(np.clip(x[0]@y[0],0,1));light=max(0.,1-abs(x[1]-y[1])*2);texture=max(0.,1-abs(x[2]-y[2])*5)
        return .72*color+.16*light+.12*texture
    return round(float(np.median([max(score(x,y) for y in b) for x in a])),4)


def gallery(state,assets):
    pieces=state.get('base',{}).get('pieces',[]);out=[]
    # Samples at three spaced timeline positions; no extra private media files.
    total=state['base']['frames'];positions=[int(total*f) for f in (.15,.4,.7)]
    cursor=0
    for p in pieces:
        n=p['length']
        for t in positions:
            if cursor<=t<cursor+n and n>=15:
                length=min(60,n);at=p['start']+min(n-length,max(0,t-cursor-length//2))
                out.extend(samples(assets.get(p['asset'],{}),at,length))
        cursor+=n
    return tuple(out)
