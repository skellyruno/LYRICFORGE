"""Opt-in component renderer for explicit, masked surreal compositions.
No identity inference, metric depth, automatic scene insertion or editor defaults.
"""
import math
import cv2 as cv
import numpy as np
from studio_mv_editorial import affine_roi


def _image(frame):
    if frame.ndim!=3 or frame.shape[2]!=3 or frame.dtype!=np.uint8 or min(frame.shape[:2])<8 or max(frame.shape[:2])>4096:
        raise ValueError('Expected bounded BGR image')


def _matte(mask,shape):
    a=np.asarray(mask,dtype=np.float32)
    if a.shape!=shape or not np.isfinite(a).all() or a.min()<0 or a.max()>1:
        raise ValueError('Expected matching normalized matte')
    return a


def selected_subject(frame,row,*,strict=False):
    """Only a torso-supported per-pose matte is allowed, never all-person fallback."""
    from studio_performer_continuity import encode_subject_mask,subject_matte
    _image(frame)
    if row is None:return None
    mask=row.get('pose_mask')
    if strict:
        from studio_mv_subject_gate import select_component
        mask=select_component(mask,row['points'],row['valid'])
    encoded=encode_subject_mask(mask,row['points'],row['valid'])
    return subject_matte(encoded,frame.shape[1],frame.shape[0])


def warp_environment(frame,amount,phase=0.):
    """Bounded reversible-looking optical distortion; no scene reconstruction."""
    _image(frame)
    if not math.isfinite(amount) or not -.22<=amount<=.22 or not math.isfinite(phase):raise ValueError('Invalid warp')
    if amount==0:return frame.copy()
    h,w=frame.shape[:2];y,x=np.indices((h,w),dtype=np.float32)
    u=(x-(w-1)/2)/w;v=(y-(h-1)/2)/h
    weight=np.clip(1-4*(u*u+v*v),0,1)
    dx=amount*w*weight*np.sin(2*math.pi*v+phase)*.35
    dy=amount*h*weight*np.sin(2*math.pi*u+phase)*.35
    return cv.remap(frame,x+dx,y+dy,cv.INTER_LINEAR,borderMode=cv.BORDER_REFLECT_101)


def radial(background,subject,mask,*,copies=6,radius=.20,height=.30,phase=0.,foreground=None,light=0.):
    """Render bounded transformed copies; explicit foreground wins over all copies.
    The optional lighting adjustment is a local luminance proxy, not relighting.
    Coordinates are normalized to the shorter canvas side; angle is in radians.
    """
    _image(background);_image(subject)
    if not isinstance(copies,int) or not 1<=copies<=12 or not all(map(math.isfinite,(radius,height,phase,light))) or not 0<=radius<=.45 or not .05<=height<=.8 or not 0<=light<=.5:
        raise ValueError('Invalid radial arrangement')
    a=_matte(mask,subject.shape[:2]);h,w=background.shape[:2]
    occ=None if foreground is None else _matte(foreground,(h,w))
    support=a>.5
    if not .003<=support.mean()<=.85:raise ValueError('Unusable selected subject')
    yy,xx=np.where(a>.01);x0,x1=int(xx.min()),int(xx.max())+1;y0,y1=int(yy.min()),int(yy.max())+1
    crop=a[y0:y1,x0:x1];rgb=subject[y0:y1,x0:x1].astype(np.float32)/255
    rgba=np.dstack([rgb*crop[:,:,None],crop]);ch,cw=crop.shape
    scale=height*min(h,w)/ch;center=(w/2,h/2);out=background.astype(np.float32)/255
    luma=cv.cvtColor(out,cv.COLOR_BGR2GRAY);source_luma=float(np.mean(cv.cvtColor(rgb,cv.COLOR_BGR2GRAY)[crop>.5]))
    for i in range(copies):
        angle=phase+2*math.pi*i/copies
        px=center[0]+radius*min(h,w)*math.sin(angle);py=center[1]-radius*min(h,w)*math.cos(angle)
        m=cv.getRotationMatrix2D((cw/2,ch/2),-math.degrees(angle),scale);m[:,2]+=(px-cw/2,py-ch/2)
        roi,layer=affine_roi(rgba,m,(w,h))
        if roi is None:continue
        alpha=layer[:,:,3:4];color=layer[:,:,:3]
        if light:
            ix=int(np.clip(round(px),0,w-1));iy=int(np.clip(round(py),0,h-1));r=max(2,round(min(h,w)*.04))
            local=float(luma[max(0,iy-r):iy+r+1,max(0,ix-r):ix+r+1].mean())
            gain=1+light*(np.clip((local+.15)/(source_luma+.15),.65,1.35)-1)
            color=np.minimum(color*gain,alpha)
        out[roi]=color+out[roi]*(1-alpha)
    if occ is not None:out=out*(1-occ[:,:,None])+background.astype(np.float32)/255*occ[:,:,None]
    return np.rint(np.clip(out,0,1)*255).astype(np.uint8)


class ShotGate:
    """Fail closed on missing masks, abrupt source cuts or unstable subject size.
    Preflight the entire requested shot before committing any output frames.
    """
    def __init__(self):
        self.previous=None;self.geometry=None;self.failed=False

    def check(self,frame,mask):
        if self.failed:return False
        _image(frame)
        if mask is None:self.failed=True;return False
        a=_matte(mask,frame.shape[:2]);y,x=np.where(a>.5)
        if not .003<=len(x)/a.size<=.85:self.failed=True;return False
        h,w=a.shape;geometry=np.array([x.mean()/w,y.mean()/h,(x.max()-x.min()+1)/w,(y.max()-y.min()+1)/h])
        small=cv.resize(frame,(96,54),interpolation=cv.INTER_AREA).astype(np.float32)
        if self.previous is not None:
            delta=float(np.mean(np.abs(small-self.previous)))/255
            ratios=geometry[2:]/self.geometry[2:]
            if delta>.18 or np.linalg.norm(geometry[:2]-self.geometry[:2])>.12 or np.any((ratios<.70)|(ratios>1.43)):
                self.failed=True;return False
        self.previous=small;self.geometry=geometry
        return True
