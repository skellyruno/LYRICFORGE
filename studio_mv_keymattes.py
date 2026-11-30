"""Experimental keyframe-guided object mattes, independent of human pose.
Explicit annotated endpoint masks; no automatic identity or cross-cut recovery.
"""
import cv2 as cv
import numpy as np


def _mask(value, shape):
    m=np.asarray(value,dtype=np.float32)
    if m.shape!=shape or not np.isfinite(m).all() or np.any((m<0)|(m>1)):
        raise ValueError('Invalid keyframe matte')
    return (m>=.5).astype(np.uint8)


def _check(m, complete):
    if not .003<=m.mean()<=.65:raise ValueError('Unusable subject area')
    if complete and (m[:2].any() or m[-2:].any() or m[:,:2].any() or m[:,-2:].any()):
        raise ValueError('Subject touches source boundary')


def _flow(a,b):
    """Map from b back to a, with bidirectional and photometric checks."""
    h,w=a.shape;yy,xx=np.indices((h,w),dtype=np.float32)
    args=(None,.5,4,35,4,7,1.5,0)
    backward=cv.calcOpticalFlowFarneback(b,a,*args)
    forward=cv.calcOpticalFlowFarneback(a,b,*args)
    mx,my=xx+backward[:,:,0],yy+backward[:,:,1]
    old=cv.remap(a,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
    rev=cv.remap(forward,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
    valid=(np.linalg.norm(backward+rev,axis=2)<1.8)&(cv.absdiff(b,old)<28)&(mx>=1)&(mx<w-2)&(my>=1)&(my<h-2)
    return mx,my,valid


def _transport(m,flow):
    mx,my,valid=flow
    moved=cv.remap(m.astype(np.float32),mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
    support=moved>=.5
    if not support.any():raise ValueError('Empty transported subject')
    return moved,float(valid[support].mean())


def interpolate_mattes(frames, anchors, *, require_complete=True, cancel=lambda:None):
    """Preflight one shot (<=120 frames), with anchors <=8 frames apart.

    Reject ambiguous propagation, mismatched anchors or cuts. The caller must
    publish nothing unless the entire shot is returned. Each input keyframe
    is authoritative, but it must agree with transport from the other end.
    """
    n=len(frames)
    if not 2<=n<=120 or not isinstance(anchors,dict) or any(type(k) is not int for k in anchors):
        raise ValueError('Invalid keyframe shot')
    keys=sorted(anchors)
    if keys[0:1]!=[0] or keys[-1:]!=[n-1] or any(b-a>8 for a,b in zip(keys,keys[1:])):
        raise ValueError('Keyframes must bracket shot, maximum 8-frame gap')
    shape=frames[0].shape
    if len(shape)!=3 or shape[2]!=3 or min(shape[:2])<32 or max(shape[:2])>1920:
        raise ValueError('Invalid subject frame')
    gray=[]
    for f in frames:
        cancel()
        if f.shape!=shape or f.dtype!=np.uint8:raise ValueError('Inconsistent subject frame')
        gray.append(cv.cvtColor(f,cv.COLOR_BGR2GRAY))
    masks={i:_mask(anchors[i],shape[:2]) for i in keys}
    for m in masks.values():_check(m,require_complete)
    out=[None]*n;report=[]
    for a,b in zip(keys,keys[1:]):
        forward={a:masks[a].astype(np.float32)};reverse={b:masks[b].astype(np.float32)};scores=[]
        for i in range(a+1,b+1):
            cancel()
            if np.mean(cv.absdiff(cv.resize(gray[i-1],(96,54)),cv.resize(gray[i],(96,54))))/255>.18:
                raise ValueError('Subject shot cut')
            forward[i],score=_transport(forward[i-1],_flow(gray[i-1],gray[i]));scores.append(score)
        for i in range(b-1,a-1,-1):
            cancel();reverse[i],score=_transport(reverse[i+1],_flow(gray[i+1],gray[i]));scores.append(score)
        if min(scores)<.65:raise ValueError('Keyframe flow lost')
        for i in range(a,b+1):
            f,r=forward[i],reverse[i];fb=f>=.5;rb=r>=.5
            iou=float(np.count_nonzero(fb&rb)/max(1,np.count_nonzero(fb|rb)))
            if iou<.72:raise ValueError('Keyframe mattes disagree')
            t=(i-a)/(b-a);m=masks[i] if i in masks else ((1-t)*f+t*r>=.5).astype(np.uint8)
            _check(m,require_complete);out[i]=cv.GaussianBlur(m.astype(np.float32),(3,3),.65)
            row={'frame':i,'anchor':i in masks,'agreement':iou,'min_flow':min(scores)}
            if i==a and report:
                report[-1]['agreement']=min(report[-1]['agreement'],iou)
                report[-1]['min_flow']=min(report[-1]['min_flow'],min(scores))
            else:report.append(row)
    return out,report
