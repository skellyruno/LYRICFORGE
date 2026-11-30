"""Calibrated crop-level recognition of an explicitly enrolled fictional prop.
Uses fresh spatial evidence in the selected crop, plus a global crop embedding.
Shares the pinned model and part banks with PartLocator, not an independent model.
Separate crop calibration is required; no real-person identity recognition.
"""
import cv2 as cv
import numpy as np
from studio_mv_object_memory import unit


class PartCropMemory:
    """Single explicitly enrolled object; immutable snapshot of its part banks.
    Keep training views, crop calibration and evaluation disjoint. Independent
    calibration does not make the two spatial gates statistically independent.
    """
    def __init__(self, locator):
        if locator.parts is None or locator.name not in locator.memory.gallery:
            raise ValueError('Enroll object parts first')
        self.name=locator.name
        self.matte=locator.matte
        self.encoder=locator.memory.encoder
        self.gallery={self.name:np.array(locator.memory.gallery[self.name],copy=True)}
        self.parts=[np.array(p,copy=True) for p in locator.parts]
        self.bg=np.array(locator.matte.bg,copy=True)
        self.policy={}

    def evidence(self,crop):
        v,_,valid,_=self.matte._features(crop)
        v=v[valid>.99]
        if len(v)<16:raise ValueError('Insufficient valid crop patches')
        def match(bank):
            return np.concatenate([np.partition(v[i:i+256]@bank.T,-3,axis=1)[:,-3:].mean(1) for i in range(0,len(v),256)])
        bg=match(self.bg)
        parts=[float(np.quantile(match(b)-bg,.90)) for b in self.parts]
        global_score=float(np.max(self.gallery[self.name]@unit(self.encoder.embed(crop))))
        return {'score':global_score+2*min(parts),'crop_score':global_score,'parts':parts}

    def calibrate(self,name,positive,negative):
        self.policy.clear()
        if name!=self.name or not 3<=len(positive)<=32 or not 3<=len(negative)<=64:
            raise ValueError('Need separate positive and negative crop calibration')
        p=[self.evidence(v) for v in positive];n=[self.evidence(v) for v in negative]
        if any(r['crop_score']>.99999 for r in p):raise ValueError('Calibration positives duplicate enrollment')
        if any(min(r['parts'])<.025 for r in p):raise ValueError('Missing complete object part evidence')
        low=min(r['score'] for r in p);high=max(r['score'] for r in n)
        if low-high<.06:raise ValueError('Part crop calibration not separable')
        self.policy[name]={'threshold':(low+high)/2,'positive_floor':low,'negative_ceiling':high}
        return dict(self.policy[name])

    def query(self,crop):
        p=self.policy.get(self.name)
        if p is None:return None
        r=self.evidence(crop)
        if r['score']<p['threshold'] or min(r['parts'])<.025:return None
        return dict(r,object=self.name,threshold=p['threshold'])

    def query_matte(self,crop,mask,proposal):
        """Check a speculative silhouette at its own scale and location."""
        a=np.asarray(mask,dtype=np.float32)
        if a.shape!=crop.shape[:2] or not np.isfinite(a).all() or a.min()<0 or a.max()>1:
            raise ValueError('Invalid speculative object matte')
        h,w=a.shape
        if not isinstance(proposal,(tuple,list)) or len(proposal)!=4 or any(type(v) is not int for v in proposal):
            raise ValueError('Invalid localization proposal')
        x,y,X,Y=proposal
        if not 0<=x<X<=w or not 0<=y<Y<=h:raise ValueError('Invalid localization proposal')
        m=a>=.5;area=int(m.sum())
        if area<64 or np.count_nonzero(m[y:Y,x:X])<.85*area:return None
        u,v,ww,hh=cv.boundingRect(m.astype(np.uint8))
        from studio_mv_object_locator import iou
        if iou((u,v,u+ww,v+hh),proposal)<.35:return None
        pad=max(2,round(.07*max(ww,hh)));u,v,U,V=max(0,u-pad),max(0,v-pad),min(w,u+ww+pad),min(h,v+hh+pad)
        if min(U-u,V-v)<32:return None
        r=self.query(crop[v:V,u:U])
        if r is not None:r['recognition_crop']=[u,v,U,V]
        return r
