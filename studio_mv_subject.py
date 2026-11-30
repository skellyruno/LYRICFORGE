"""Experimental user-seeded object matte tracking, not semantic recognition.
Short continuous shots only. Never reacquire across a cut or a lost subject.
"""
import cv2 as cv
import numpy as np


def polygon_matte(frame, polygon):
    """An explicit normalized polygon, not an automatic subject detector."""
    h,w=frame.shape[:2];p=np.asarray(polygon,dtype=np.float32)
    if p.ndim!=2 or p.shape[1]!=2 or not 3<=len(p)<=128 or not np.isfinite(p).all() or np.any((p<0)|(p>1)):
        raise ValueError('Invalid subject polygon')
    m=np.zeros((h,w),np.uint8)
    cv.fillPoly(m,[np.rint(p*[w-1,h-1]).astype(np.int32)],1)
    return m.astype(np.float32)


class SeededSubject:
    """Flow transport + locally seeded segmentation with strict failure gates."""
    def __init__(self, require_complete=True):
        self.complete=require_complete;self.previous=None;self.mask=None;self.failed=False;self.steps=0

    def _reject(self, reason):
        self.failed=True
        raise ValueError(reason)

    def _check(self, mask):
        h,w=mask.shape
        if not .003<=mask.mean()<=.65:self._reject('Unusable subject area')
        if self.complete and (mask[:2].any() or mask[-2:].any() or mask[:,:2].any() or mask[:,-2:].any()):
            self._reject('Subject touches source boundary')

    @staticmethod
    def _bins(frame):
        lab=cv.cvtColor(frame,cv.COLOR_BGR2LAB).astype(np.int32)//16
        return lab[:,:,0]*256+lab[:,:,1]*16+lab[:,:,2]

    def update(self,frame,seed=None):
        if self.failed:self._reject('Subject track already lost')
        if frame.ndim!=3 or frame.shape[2]!=3 or frame.dtype!=np.uint8 or min(frame.shape[:2])<32 or max(frame.shape[:2])>1920:
            self._reject('Invalid subject frame')
        h,w=frame.shape[:2];gray=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
        if self.previous is None:
            if seed is None or seed.shape!=(h,w) or not np.isfinite(seed).all() or np.any((seed<0)|(seed>1)):
                self._reject('Explicit subject seed required')
            mask=(seed>=.5).astype(np.uint8);self._check(mask)
            self.previous=gray;self.mask=mask;self.steps=1
            kernel=cv.getStructuringElement(cv.MORPH_ELLIPSE,(9,9))
            fg=cv.erode(mask,kernel)>0;bg=(cv.dilate(mask,kernel,iterations=3)>0)&(cv.dilate(mask,kernel)==0)
            bins=self._bins(frame)
            self.fg=np.bincount(bins[fg],minlength=4096)+.25;self.bg=np.bincount(bins[bg],minlength=4096)+.25
            self.fg/=self.fg.sum();self.bg/=self.bg.sum()
            return cv.GaussianBlur(mask.astype(np.float32),(3,3),.65),{'seed':True,'agreement':1.,'area':float(mask.mean())}
        if seed is not None or gray.shape!=self.previous.shape or self.steps>=900:self._reject('Invalid subject continuation')
        if np.mean(cv.absdiff(cv.resize(gray,(96,54)),cv.resize(self.previous,(96,54))))/255>.18:
            self._reject('Subject shot cut')
        yy,xx=np.indices((h,w),dtype=np.float32)
        # Use a broader-window retry only on failure, with identical quality gates.
        best=None
        for win in (19,35,55):
            args=(None,.5,4,win,4,7,1.5,0)
            back=cv.calcOpticalFlowFarneback(gray,self.previous,*args)
            forward=cv.calcOpticalFlowFarneback(self.previous,gray,*args)
            mx,my=xx+back[:,:,0],yy+back[:,:,1]
            warped=cv.remap(self.mask.astype(np.float32),mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
            before=cv.remap(self.previous,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
            opposite=cv.remap(forward,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
            valid=(np.linalg.norm(back+opposite,axis=2)<1.6)&(cv.absdiff(gray,before)<26)&(mx>=1)&(mx<w-2)&(my>=1)&(my<h-2)
            transport=(warped>=.5).astype(np.uint8);support=transport.astype(bool)
            if not support.any():continue
            agreement=float(valid[support].mean());ratio=transport.sum()/self.mask.sum()
            if agreement>=.66 and .75<=ratio<=1.33:
                best=(transport,support,valid,agreement,win);break
        if best is None:self._reject('Subject flow lost')
        transport,support,valid,agreement,win=best
        radius=max(2,round(min(h,w)*.009));kernel=cv.getStructuringElement(cv.MORPH_ELLIPSE,(2*radius+1,2*radius+1))
        outer=cv.dilate(transport,kernel,iterations=2);inner=cv.erode(transport,kernel)
        bins=self._bins(frame);background_like=self.bg[bins]>8*self.fg[bins]
        sure=(inner>0)&valid&~background_like
        if sure.sum()<64:self._reject('Insufficient subject core')
        labels=np.full((h,w),cv.GC_BGD,np.uint8);labels[outer>0]=cv.GC_PR_BGD;labels[support]=cv.GC_PR_FGD;labels[sure]=cv.GC_FGD;labels[background_like&~sure]=cv.GC_BGD
        y,x=np.where(outer);sl=np.s_[max(0,y.min()-3):min(h,y.max()+4),max(0,x.min()-3):min(w,x.max()+4)]
        local=labels[sl].copy()
        try:cv.grabCut(frame[sl].copy(),local,None,np.zeros((1,65),np.float64),np.zeros((1,65),np.float64),1,cv.GC_INIT_WITH_MASK)
        except cv.error:self._reject('Subject segmentation failed')
        mask=np.zeros_like(transport);mask[sl]=((local==cv.GC_FGD)|(local==cv.GC_PR_FGD)).astype(np.uint8)
        # Retain only connected components with trusted transported core.
        _,components,_,_=cv.connectedComponentsWithStats(mask,connectivity=8)
        ids=np.unique(components[sure]);ids=ids[ids!=0]
        mask=np.isin(components,ids).astype(np.uint8)
        iou=float(np.count_nonzero(mask&transport)/max(1,np.count_nonzero(mask|transport)))
        if iou<.72 or not .78<=mask.sum()/transport.sum()<=1.28:self._reject('Subject silhouette changed too abruptly')
        self._check(mask);self.previous=gray;self.mask=mask;self.steps+=1
        return cv.GaussianBlur(mask.astype(np.float32),(3,3),.65),{'seed':False,'agreement':agreement,'iou':iou,'area':float(mask.mean()),'flow_window':win}
