"""Opt-in depth from a reviewed stationary surface plate; no moving occluder support.
Checks every source frame, rejects out-of-region effects and any detected change.
Relative depth remains monocular, not a metric or inferred ground plane.
"""
import math
import cv2 as cv
import numpy as np
from studio_scene_depth import normalize


def bounds(region, width, height):
    if not isinstance(region,(list,tuple)) or len(region)!=4 or not all(type(v) in (int,float) and math.isfinite(v) for v in region):
        raise ValueError('Invalid stationary surface region')
    x,y,w,h=region
    if min(x,y)<0 or min(w,h)<.1 or x+w>1 or y+h>1 or w*h>.55:raise ValueError('Invalid stationary surface bounds')
    return round(x*width),round(y*height),round((x+w)*width),round((y+h)*height)


class StaticSurfaceDepth:
    """Median plate with three disjoint temporal-block depth checks and per-frame appearance checks."""
    def __init__(self, model, frames, region, *, cancel=lambda:None):
        self.region=region;self.shape=None;small=[];self.previous=None
        for frame in frames:
            cancel()
            if len(small)>=360:raise ValueError('Stationary surface supports at most 360 frames')
            if self.shape is None:self.shape=frame.shape
            if frame.shape!=self.shape or frame.dtype!=np.uint8 or frame.ndim!=3 or frame.shape[2]!=3:raise ValueError('Invalid stationary source frame')
            h,w=frame.shape[:2]
            if min(h,w)<32 or max(h,w)>1920:raise ValueError('Invalid stationary source size')
            scale=min(1,640/max(h,w));self.size=(round(w*scale),round(h*scale))
            if (len(small)+1)*self.size[0]*self.size[1]>84_000_000:raise ValueError('Stationary surface analysis memory budget exceeded')
            small.append(cv.resize(frame,self.size,interpolation=cv.INTER_AREA))
        if len(small)<6:raise ValueError('Stationary surface requires at least six frames')
        self.n=len(small);self.checked=0;self.max_mean=0.;self.max_block=0.;self.min_gradient=1.;self.max_changed_fraction=0.
        # Bound median scratch space by strip, not the entire frame stack.
        def median(rows):
            out=np.empty_like(rows[0])
            for i in range(0,out.shape[0],16):
                cancel();out[i:i+16]=np.median(np.stack([f[i:i+16] for f in rows]),axis=0).astype(np.uint8)
            return out
        plate=median(small)
        self.rect=bounds(region,*self.size);self.full_rect=bounds(region,self.shape[1],self.shape[0])
        self.reference=self._patch(plate);self.gradient=self._gradient(self.reference)
        self.norm=float(np.linalg.norm(self.gradient))
        if self.norm/np.sqrt(self.reference.shape[0]*self.reference.shape[1])<8:raise ValueError('Stationary surface lacks reliable structure')
        for frame in small:cancel();self._verify(frame)
        self.previous=None;self.checked=0
        scale=min(1,320/max(self.size));ds=(max(14,round(self.size[0]*scale)),max(14,round(self.size[1]*scale)))
        def infer(img):
            cancel();raw=model.infer(cv.resize(img,ds,interpolation=cv.INTER_AREA))
            if raw.shape!=(ds[1],ds[0]) or not np.isfinite(raw).all() or np.ptp(raw)<1e-6:raise ValueError('Invalid stationary plate depth')
            return normalize(raw)
        reference=infer(plate);l,t,r,b=bounds(region,*ds);ref=reference[t:b,l:r];qref=np.percentile(ref,[10,50,90]);self.consensus=[]
        if qref[2]-qref[0]<.08:raise ValueError('Stationary plate depth lacks local contrast')
        for i in range(3):
            local=infer(median(small[i*self.n//3:(i+1)*self.n//3]))[t:b,l:r];q=np.percentile(local,[10,50,90])
            if q[2]-q[0]<.08:raise ValueError('Stationary plate depth lacks local contrast')
            gain=float((qref[2]-qref[0])/(q[2]-q[0]));offset=float(qref[1]-gain*q[1]);correlation=float(np.corrcoef(local.ravel(),ref.ravel())[0,1]);residual=float(np.percentile(np.abs(local*gain+offset-ref),90))
            if not all(math.isfinite(v) for v in (gain,offset,correlation,residual)) or not .5<=gain<=2 or abs(offset)>.45 or correlation<.97 or residual>.065:raise ValueError('Stationary plate depth consensus failed')
            self.consensus.append(dict(correlation=correlation,aligned_p90_residual=residual,gain=gain,offset=offset))
        # Compare local geometry but keep the main plate's original depth values.
        self.depth=cv.resize(reference,(self.shape[1],self.shape[0]),interpolation=cv.INTER_LINEAR)

    def _patch(self, image):
        l,t,r,b=self.rect
        return cv.GaussianBlur(image[t:b,l:r],(5,5),0)

    @staticmethod
    def _gradient(patch):
        g=cv.cvtColor(patch,cv.COLOR_BGR2GRAY).astype(np.float32)
        return np.stack([cv.Sobel(g,cv.CV_32F,1,0),cv.Sobel(g,cv.CV_32F,0,1)])

    def _verify(self, small):
        gray=cv.cvtColor(small,cv.COLOR_BGR2GRAY)
        if self.previous is not None and np.mean(cv.absdiff(gray,self.previous))/255>.18:raise ValueError('Stationary shot contains a cut')
        self.previous=gray
        p=self._patch(small);error=np.abs(p.astype(np.float32)-self.reference);g=self._gradient(p)
        correlation=float(np.sum(g*self.gradient)/max(1e-6,np.linalg.norm(g)*self.norm))
        mean=float(error.mean());block=float(cv.resize(error.mean(2),(8,8),interpolation=cv.INTER_AREA).max())
        # Reject concentrated appearance changes as well as overall drift.
        changed=float(np.mean(error.max(2)>12))
        if mean>4 or block>7 or correlation<.80 or changed>.025:raise ValueError('Stationary surface changed or is occluded')
        self.max_mean=max(self.max_mean,mean);self.max_block=max(self.max_block,block);self.min_gradient=min(self.min_gradient,correlation);self.max_changed_fraction=max(self.max_changed_fraction,changed)

    def update(self,frame):
        if frame.shape!=self.shape or frame.dtype!=np.uint8 or self.checked>=self.n:raise ValueError('Stationary surface clock mismatch')
        self._verify(cv.resize(frame,self.size,interpolation=cv.INTER_AREA));self.checked+=1
        return self.depth,{'cut':False}

    def check_placement(self,art,pos,anchor,registration,contact_lock):
        h,w=self.shape[:2];l,t,r,b=self.full_rect;x,y,height=pos
        if not all(math.isfinite(v) for v in (*pos,*anchor)):raise ValueError('Invalid stationary placement')
        if registration is None:
            yy,xx=np.where(art[:,:,3]>4)
            if not len(xx):raise ValueError('Empty stationary artwork')
            reg=(xx.min(),yy.min(),xx.max()+1,yy.max()+1)
        else:reg=registration
        ch=reg[3]-reg[1];cw=reg[2]-reg[0]
        if min(ch,cw)<=0:raise ValueError('Invalid stationary registration')
        th=round(height*h);tw=max(1,round(th*cw/ch));left=round(x*w-tw/2);bottom=round(y*h);top=bottom-th
        # Include worst allowed planted-pose shift and a full anchor lighting patch.
        if contact_lock:bottom+=math.ceil(th*.25)
        px,py=round(anchor[0]*(w-1)),round(anchor[1]*(h-1));rr=max(2,round(min(h,w)*.07))
        if not (l<=left and left+tw<=r and t<=top and bottom<=b and l<=px-rr and px+rr<r and t<=py-rr and py+rr<b):raise ValueError('Participant or lighting anchor outside stationary surface')

    def verify_output(self,frame,result):
        l,t,r,b=self.full_rect
        if any(np.any(a!=z) for a,z in ((frame[:t],result[:t]),(frame[b:],result[b:]),(frame[t:b,:l],result[t:b,:l]),(frame[t:b,r:],result[t:b,r:]))):raise ValueError('Participant shadow or artwork escaped stationary surface')

    def report(self):
        if self.checked!=self.n:raise ValueError('Incomplete stationary surface clock')
        return dict(mode='explicit_stationary_surface',frames=self.checked,region=list(self.region),depth_inferences=4,plate_consensus=self.consensus,max_mean_difference=self.max_mean,max_block_difference=self.max_block,min_gradient_correlation=self.min_gradient,max_changed_fraction=self.max_changed_fraction,scope='Appearance-checked stationary region only; not dynamic occlusion, camera tracking, or metric ground geometry.')
