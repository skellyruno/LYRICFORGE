"""Experimental fictional-object patch matting in an explicitly selected crop.
Uses the already pinned local DINOv2 encoder, not an identity or detection model.
A learned coarse mask is refined with color evidence; no invented hidden limbs.
"""
import cv2 as cv
import numpy as np
from studio_mv_object_memory import tensor
from studio_mv_keymattes import _flow, _transport


class PatchObjectMatte:
    def __init__(self, encoder, side=518):
        if side not in (224,518) or encoder.output!='last_hidden_state':
            raise ValueError('Object model must expose spatial patch tokens')
        self.encoder=encoder;self.side=side;self.grid=side//14;self.fg=None;self.bg=None

    def _features(self,image,mask=None):
        if image.dtype!=np.uint8 or image.ndim!=3 or image.shape[2]!=3 or min(image.shape[:2])<32 or max(image.shape[:2])>1920:
            raise ValueError('Invalid selected object picture')
        h,w=image.shape[:2];side=self.side;g=self.grid;s=side/max(h,w);nw,nh=max(1,round(w*s)),max(1,round(h*s));x,y=(side-nw)//2,(side-nh)//2
        valid=np.zeros((side,side),np.float32);valid[y:y+nh,x:x+nw]=1
        a=None
        if mask is not None:
            m=np.asarray(mask,dtype=np.float32)
            if m.shape!=(h,w) or not np.isfinite(m).all() or np.any((m<0)|(m>1)) or not .01<=m.mean()<=.85:
                raise ValueError('Invalid object enrollment matte')
            a=np.zeros_like(valid);a[y:y+nh,x:x+nw]=cv.resize(m,(nw,nh),interpolation=cv.INTER_AREA)
            a=cv.resize(a,(g,g),interpolation=cv.INTER_AREA).ravel()
        v=np.asarray(self.encoder.session.run(['last_hidden_state'],{self.encoder.input.name:tensor(image,side)})[0],np.float32)
        if v.shape!=(1,g*g+1,384) or not np.isfinite(v).all():raise RuntimeError('Invalid object patch tensor')
        v=v[0,1:];norm=np.linalg.norm(v,axis=1,keepdims=True)
        if np.any(norm<1e-6):raise RuntimeError('Empty object patch tensor')
        v=v/norm
        return v,a,cv.resize(valid,(g,g),interpolation=cv.INTER_AREA).ravel(),(x,y,nw,nh)

    def fit(self,views):
        if not isinstance(views,(list,tuple)) or not 1<=len(views)<=4:raise ValueError('Need one to four annotated object views')
        self.fg=self.bg=None;fg=[];bg=[]
        for image,mask in views:
            v,a,valid,_=self._features(image,mask)
            f=v[(a>.85)&(valid>.99)];b=v[(a<.03)&(valid>.99)]
            if min(len(f),len(b))<8:raise ValueError('Insufficient foreground/background patches')
            fg.append(f);bg.append(b)
        def bank(parts):
            v=np.concatenate(parts);n=min(len(v),2048);return np.ascontiguousarray(v[np.linspace(0,len(v)-1,n,dtype=int)])
        self.fg=bank(fg);self.bg=bank(bg)
        return {'foreground_patches':len(self.fg),'background_patches':len(self.bg)}

    def predict(self,image,*,require_complete=False):
        if self.fg is None or self.bg is None:raise ValueError('Enroll annotated object views first')
        v,_,valid,(x,y,nw,nh)=self._features(image);side=self.side;g=self.grid;h,w=image.shape[:2]
        def match(bank):
            chunks=[]
            for i in range(0,len(v),256):
                s=v[i:i+256]@bank.T;chunks.append(np.partition(s,-3,axis=1)[:,-3:].mean(axis=1))
            return np.concatenate(chunks)
        delta=match(self.fg)-match(self.bg)
        d=cv.resize(delta.reshape(g,g),(side,side),interpolation=cv.INTER_LINEAR)[y:y+nh,x:x+nw]
        d=cv.resize(d,(w,h),interpolation=cv.INTER_LINEAR)
        gc=np.where(d>.07,cv.GC_FGD,np.where(d<-.07,cv.GC_BGD,np.where(d>0,cv.GC_PR_FGD,cv.GC_PR_BGD))).astype(np.uint8)
        fg_count=int(np.count_nonzero(gc==cv.GC_FGD));bg_count=int(np.count_nonzero(gc==cv.GC_BGD))
        if min(fg_count,bg_count)<max(16,round(h*w*.005)):raise ValueError('Ambiguous object patch evidence')
        cv.grabCut(image,gc,None,np.zeros((1,65),np.float64),np.zeros((1,65),np.float64),3,cv.GC_INIT_WITH_MASK)
        m=np.isin(gc,[cv.GC_FGD,cv.GC_PR_FGD]).astype(np.uint8)
        count,labels,stats,_=cv.connectedComponentsWithStats(m,connectivity=8)
        if count<2:raise ValueError('Missing object component')
        order=np.argsort(stats[1:,cv.CC_STAT_AREA])[::-1]+1;main=order[0];main_area=stats[main,cv.CC_STAT_AREA]
        # Do not silently discard a substantial disconnected limb/other object.
        if len(order)>1 and stats[order[1],cv.CC_STAT_AREA]>.18*main_area:raise ValueError('Ambiguous disconnected object components')
        clean=labels==main;area=float(clean.mean())
        if not .003<=area<=.85:raise ValueError('Unusable object silhouette')
        if require_complete and (clean[:2].any() or clean[-2:].any() or clean[:,:2].any() or clean[:,-2:].any()):raise ValueError('Object touches selected crop boundary')
        return clean.astype(np.float32),{'area':area,'foreground_seed_fraction':fg_count/(h*w),'background_seed_fraction':bg_count/(h*w),'removed_pixels':int(m.sum()-main_area)},d


def isolate_shot(frames,matte,*,memory,object_name,require_complete=True,proposals=None,cancel=lambda:None):
    """Fresh model matte each frame, bounded same-region shot, fail closed on loss.
    Explicit selected region and calibrated fictional-object retrieval are required.
    Caller must preflight before publishing anything.
    """
    if not 2<=len(frames)<=120:raise ValueError('Object shot must contain 2–120 frames')
    if not isinstance(object_name,str) or object_name not in memory.policy:raise ValueError('Calibrate the selected fictional object first')
    if proposals is not None:
        from studio_mv_part_crop_memory import PartCropMemory
        if not isinstance(memory,PartCropMemory) or len(proposals)!=len(frames):raise ValueError('Matte-guided recognition requires a calibrated part crop memory and one proposal per frame')
    previous=None;old_gray=None;out=[];rows=[];shape=frames[0].shape
    if len(shape)!=3 or shape[2]!=3 or min(shape[:2])<32 or max(shape[:2])>1920 or len(frames)*shape[0]*shape[1]>32_000_000:raise ValueError('Invalid or excessive object shot size')
    for i,frame in enumerate(frames):
        cancel()
        if frame.shape!=shape or frame.dtype!=np.uint8:raise ValueError('Object shot dimensions changed')
        h,w=frame.shape[:2];s=min(1.,320/max(h,w));size=(round(w*s),round(h*s))
        gray=cv.cvtColor(cv.resize(frame,size,interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
        if old_gray is not None and np.mean(cv.absdiff(cv.resize(old_gray,(96,54)),cv.resize(gray,(96,54))))/255>.18:raise ValueError('Object shot cut')
        if proposals is None:
            match=memory.query(frame)
            if match is None or match['object']!=object_name:raise ValueError('Selected object recognition rejected')
            mask,report,_=matte.predict(frame,require_complete=require_complete)
        else:
            mask,report,_=matte.predict(frame,require_complete=require_complete)
            match=memory.query_matte(frame,mask,proposals[i])
            if match is None or match['object']!=object_name:raise ValueError('Speculative matte recognition or localization agreement rejected')
            report['recognition_crop']=match['recognition_crop']
        report['object_score']=float(match['score'])
        small=cv.resize(mask,size,interpolation=cv.INTER_AREA)
        if previous is not None:
            moved,flow=_transport(previous,_flow(old_gray,gray));a=moved>=.5;b=small>=.5
            overlap=float(np.count_nonzero(a&b)/max(1,np.count_nonzero(a|b)))
            if flow<.65 or overlap<.65:raise ValueError('Object shot continuity lost')
            report.update(flow_consistency=flow,mask_agreement=overlap)
        out.append(mask);rows.append(dict(frame=i,**report));previous=small;old_gray=gray
    return out,rows
