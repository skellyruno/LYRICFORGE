"""Bounded compositing primitives for scene recipes. No inferred identity or depth."""
import math
from collections import deque
import cv2 as cv
import numpy as np


def affine_roi(rgba, matrix, size):
    """Equivalent zero-border bilinear warp restricted to transformed support."""
    w,h=size; sh,sw=rgba.shape[:2]
    if min(w,h)<1 or max(w,h)>4096 or rgba.ndim!=3 or rgba.shape[2]!=4 or matrix.shape!=(2,3) or not np.isfinite(matrix).all():raise ValueError('Invalid affine layer')
    corners=np.array([[-1,-1],[sw,-1],[sw,sh],[-1,sh]],np.float64)
    xy=corners@matrix[:,:2].T+matrix[:,2]
    l=max(0,math.floor(xy[:,0].min())-2);r=min(w,math.ceil(xy[:,0].max())+3)
    t=max(0,math.floor(xy[:,1].min())-2);b=min(h,math.ceil(xy[:,1].max())+3)
    if l>=r or t>=b:return None,None
    m=matrix.copy();m[:,2]-=(l,t)
    return np.s_[t:b,l:r],cv.warpAffine(rgba,m,(r-l,b-t),flags=cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)


def refine_subject(frame, alpha):
    """Keep solid mask cores; use local color evidence only on uncertain edges."""
    a=np.asarray(alpha,np.float32)
    if a.shape!=frame.shape[:2] or not np.isfinite(a).all() or a.min()<0 or a.max()>1:raise ValueError('Invalid subject matte')
    from studio_mv_edge_matte import refine_edge
    try:return refine_edge(frame,a,radius=3)[:2]
    except ValueError:return frame.copy(),a.copy()


class GhostHistory:
    """Bounded, cut-gated delayed selected-subject copies, with explicit fresh masks."""
    def __init__(self,delay=8,offset=.20,opacity=.40,pulse=False):
        if type(delay) is not int or not 1<=delay<=16 or not math.isfinite(offset) or abs(offset)>.45 or not math.isfinite(opacity) or not 0<=opacity<=.8 or type(pulse) is not bool:raise ValueError('Invalid ghost controls')
        self.delay=delay;self.offset=offset;self.opacity=opacity;self.pulse=pulse;self.history=deque(maxlen=delay+1);self.last=None;self.shape=None;self.phase=0

    def render(self,frame,matte,*,subject=None,protect=True):
        if frame.dtype!=np.uint8 or frame.ndim!=3 or frame.shape[2]!=3 or min(frame.shape[:2])<16 or max(frame.shape[:2])>1920:raise ValueError('Invalid ghost picture')
        h,w=frame.shape[:2];a=np.asarray(matte,np.float32)
        if a.shape!=(h,w) or not np.isfinite(a).all() or a.min()<0 or a.max()>1 or not .003<=np.mean(a>.5)<=.60:raise ValueError('Invalid ghost subject')
        # A selected ghost must have one dominant connected silhouette. Refuse broad
        # or competing regions instead of treating an all-person mask as identity.
        binary=cv.resize((a>.5).astype(np.uint8),(160,90),interpolation=cv.INTER_NEAREST)
        _,_,stats,_=cv.connectedComponentsWithStats(binary,connectivity=8)
        areas=sorted(stats[1:,cv.CC_STAT_AREA],reverse=True)
        if not areas or (len(areas)>1 and areas[1]>.25*areas[0]):raise ValueError('Ambiguous ghost silhouette')
        if subject is None:subject=frame
        if subject.shape!=frame.shape or subject.dtype!=np.uint8:raise ValueError('Invalid donor colors')
        gray=cv.resize(frame,(96,54),interpolation=cv.INTER_AREA).astype(np.float32)
        if self.shape!=frame.shape or self.last is not None and np.mean(np.abs(gray-self.last))/255>.18:self.history.clear();self.phase=0
        self.last=gray;self.shape=frame.shape;self.phase+=1
        y,x=np.where(a>.01);l,r,t,b=x.min(),x.max()+1,y.min(),y.max()+1
        crop=a[t:b,l:r];rgb=subject[t:b,l:r].astype(np.float32)/255
        # Store compact premultiplied crops; enforce a hard history memory budget.
        rgba=np.dstack((rgb*crop[...,None],crop)).astype(np.float16)
        retained=list(self.history)[-(self.delay):]
        if rgba.nbytes+sum(v[2].nbytes for v in retained)>192*1024*1024:raise ValueError('Ghost history exceeds memory budget')
        self.history.append((int(l),int(t),rgba))
        if len(self.history)<=self.delay or self.opacity==0:return frame.copy()
        l,t,rgba=self.history[0];rgba=rgba.astype(np.float32)
        shift=self.offset*w;matrix=np.array([[1,0,l+shift],[0,1,t]],np.float64)
        roi,layer=affine_roi(rgba,matrix,(w,h));out=frame.copy()
        if roi is None:return out
        strength=self.opacity*(.15+.85*(.5+.5*math.sin(self.phase*1.7))**4 if self.pulse else 1)
        if protect:layer*=1-a[roi][...,None]
        layer*=strength;out[roi]=np.rint(np.clip(layer[:,:,:3]+frame[roi].astype(np.float32)/255*(1-layer[:,:,3:4]),0,1)*255).astype(np.uint8)
        return out


def collage(frame,donor,progress):
    """Aspect-preserving editorial panels with staggered movement, no source retiming."""
    if not math.isfinite(progress) or not 0<=progress<=1 or frame.shape!=donor.shape or frame.dtype!=np.uint8 or donor.dtype!=np.uint8 or frame.ndim!=3 or frame.shape[2]!=3:raise ValueError('Invalid collage')
    h,w=frame.shape[:2];out=frame.copy()
    def ease(x):x=max(0.,min(1.,x));return x*x*(3-2*x)
    strength=ease(progress*7)*ease((1-progress)*7)
    if strength==0:return out
    out=np.rint(frame*(1-.62*strength)).astype(np.uint8)
    for img,rect,q in [(frame,(.055,.10,.70,.77),strength),(donor,(.70,.24,.25,.62),strength*ease((progress-.08)*8))]:
        x,y,cw,ch=[round(v*s) for v,s in zip(rect,(w,h,w,h))]
        if min(cw,ch)<2 or q<=0:continue
        ih,iw=img.shape[:2];s=max(cw/iw,ch/ih);nw,nh=max(cw,round(iw*s)),max(ch,round(ih*s));z=cv.resize(img,(nw,nh));l=(nw-cw)//2;t=(nh-ch)//2;z=z[t:t+ch,l:l+cw]
        roi=out[y:y+ch,x:x+cw];roi[:]=cv.addWeighted(roi,1-q,z,q,0)
    return out
