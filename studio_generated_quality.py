"""Technical qualification of short, already-conformed generated takes.

Deliberately separates decoded-picture evidence from the legacy footage
scout's preference for dense, naturalistic texture. No aesthetic or identity
judgment, no changes to existing stored scores.
"""
import math
import os
import subprocess
import numpy as np

W,H=96,54


def measure(frames):
    x=np.asarray(frames)
    if x.dtype!=np.uint8 or x.ndim!=4 or x.shape[1:]!=(H,W,3) or not 24<=len(x)<=180:
        raise ValueError('Expected an exact 24–180 frame generated take')
    rgb=x.astype(np.float32)/255
    g=rgb@np.array([.2126,.7152,.0722],np.float32)
    contrast=g.std(axis=(1,2))
    edge=np.abs(np.diff(g,axis=2)).mean(axis=(1,2))+np.abs(np.diff(g,axis=1)).mean(axis=(1,2))
    # A small illuminated subject on a dark stage is legitimate. Reject
    # effectively empty frames, but don't penalize negative space twice.
    chroma=(rgb.max(axis=3)-rgb.min(axis=3)).std(axis=(1,2))
    structure=(np.maximum(contrast,chroma)>=.025)&(edge>=.003)
    informative=float(structure.mean())
    if informative<.8:return None
    clip=((g<.025)|(g>.975)).mean(axis=(1,2))
    q=.4*(1-clip)+.3*np.minimum(1,np.maximum(contrast,chroma)/.18)+.3*np.minimum(1,edge/.15)
    score=float(np.mean(q))
    return round(max(.35,min(1.,score)),4)


def assess(path,offset,length):
    if type(offset) is not int or offset<0 or type(length) is not int or not 24<=length<=180:
        raise ValueError('Invalid generated take review range')
    # Registered providers already guarantee a 30 fps clock. Do not use fps
    # conversion or padding here: incomplete decoder coverage is a failure.
    args=['ffmpeg','-v','error','-nostdin','-xerror','-threads','1','-ss',f'{offset/30:.9f}',
          '-i',str(path),'-map','0:v:0','-an','-frames:v',str(length),'-vf',f'scale={W}:{H}',
          '-pix_fmt','rgb24','-f','rawvideo','-threads','1','pipe:1']
    p=subprocess.run(args,capture_output=True,timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0) if os.name=='nt' else 0)
    if p.returncode or len(p.stdout)!=length*W*H*3:return None
    return measure(np.frombuffer(p.stdout,np.uint8).reshape(length,H,W,3))
