"""Conservative temporal soft-edge consensus, not hidden-limb reconstruction.
Uses two independently transported neighboring mattes and restricts changes to
an existing narrow boundary band. No propagation across cuts or invalid flow.
"""
import cv2 as cv
import numpy as np
from studio_mv_keymattes import _flow


def temporal_edges(frames, mattes, *, radius=3, cancel=lambda:None):
    n=len(frames)
    if not 3<=n<=120 or len(mattes)!=n or type(radius) is not int or not 1<=radius<=5:
        raise ValueError('Invalid temporal edge shot')
    shape=frames[0].shape
    if len(shape)!=3 or shape[2]!=3 or min(shape[:2])<32 or max(shape[:2])>1920 or n*shape[0]*shape[1]>32_000_000:
        raise ValueError('Invalid temporal edge dimensions')
    a=[];g=[]
    for frame,matte in zip(frames,mattes):
        cancel();m=np.asarray(matte,np.float32)
        if frame.shape!=shape or frame.dtype!=np.uint8 or m.shape!=shape[:2] or not np.isfinite(m).all() or m.min()<0 or m.max()>1:
            raise ValueError('Invalid temporal edge inputs')
        a.append(m);g.append(cv.cvtColor(frame,cv.COLOR_BGR2GRAY))
    kernel=cv.getStructuringElement(cv.MORPH_ELLIPSE,(radius*2+1,radius*2+1))
    out=[m.copy() for m in a];rows=[]
    for i in range(1,n-1):
        cancel();m=a[i];binary=(m>=.5).astype(np.uint8)
        core=cv.erode(binary,kernel)>0;outer=cv.dilate(binary,kernel)>0;band=outer&~core
        warped=[];valid=[]
        for j in (i-1,i+1):
            if np.mean(cv.absdiff(cv.resize(g[j],(96,54)),cv.resize(g[i],(96,54))))/255>.18:
                raise ValueError('Temporal edge shot cut')
            mx,my,ok=_flow(g[j],g[i]);warped.append(cv.remap(a[j],mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT));valid.append(ok)
        p,q=warped
        # Both directions must agree and be photometrically/geometrically valid.
        # Only adjust an existing uncertain contour; never invent detached pixels.
        trust=band&valid[0]&valid[1]&(np.abs(p-q)<=.18)
        delta=np.clip(((p+q)*.5-m)*.5,-.20,.20)
        out[i][trust]=np.clip(m[trust]+delta[trust],0,1)
        rows.append({'frame':i,'trusted_fraction':float(trust.sum()/max(1,band.sum())),
                     'changed_fraction':float(np.count_nonzero(np.abs(out[i]-m)>.01)/m.size)})
    return out,rows
