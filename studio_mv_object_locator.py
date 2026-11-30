"""Experimental whole-frame localization for explicitly enrolled fictional props.
Requires separate full-frame calibration with annotated boxes and hard negatives.
A failed calibration never authorizes automatic insertion or matting.
"""
import cv2 as cv
import numpy as np
from studio_mv_object_memory import unit


def iou(a,b):
    inter=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
    return inter/max(1,(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-inter)


def contains(a,b):
    inter=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
    return inter/max(1,(b[2]-b[0])*(b[3]-b[1]))


class PartLocator:
    def __init__(self,matte,memory,name):
        if name not in memory.gallery or matte.fg is None or matte.bg is None:raise ValueError('Enroll fictional object and spatial matte first')
        self.matte=matte;self.memory=memory;self.name=name;self.parts=None;self.policy=None

    def fit_parts(self,views):
        """Views contain image, two disjoint manually marked visible parts."""
        self.policy=None;self.parts=None
        if not 2<=len(views)<=4:raise ValueError('Need two to four annotated part views')
        banks=[[],[]]
        for image,a,b in views:
            a=np.asarray(a,np.float32);b=np.asarray(b,np.float32)
            if a.shape!=image.shape[:2] or b.shape!=a.shape or np.any((a>.5)&(b>.5)):raise ValueError('Invalid part labels')
            for i,m in enumerate((a,b)):
                v,alpha,valid,_=self.matte._features(image,m)
                banks[i].append(v[(alpha>.75)&(valid>.99)])
        values=[np.concatenate(b) for b in banks]
        if any(len(v)<8 for v in values):raise ValueError('Insufficient part evidence')
        self.parts=[v[np.linspace(0,len(v)-1,min(1024,len(v)),dtype=int)] for v in values]
        return [len(v) for v in self.parts]

    def candidates(self,image):
        if self.parts is None:raise ValueError('Enroll visible object parts first')
        v,_,valid,(x,y,nw,nh)=self.matte._features(image);g=self.matte.grid;side=self.matte.side;h,w=image.shape[:2]
        def match(bank):
            return np.concatenate([np.partition(v[i:i+256]@bank.T,-3,axis=1)[:,-3:].mean(1) for i in range(0,len(v),256)])
        def up(d):return cv.resize(cv.resize(d.reshape(g,g),(side,side),interpolation=cv.INTER_LINEAR)[y:y+nh,x:x+nw],(w,h))
        bg=match(self.matte.bg);d=up(match(self.matte.fg)-bg);parts=[up(match(b)-bg) for b in self.parts]
        boxes=[]
        for th in (0.,.025,.05,.075):
            m=(d>th).astype(np.uint8);m=cv.morphologyEx(m,cv.MORPH_CLOSE,np.ones((9,9),np.uint8));_,_,st,_=cv.connectedComponentsWithStats(m)
            for u,vv,ww,hh,area in st[1:]:
                if area<.008*w*h or ww<32 or hh<32 or ww*hh>.80*w*h:continue
                p=round(.10*max(ww,hh));box=tuple(map(int,(max(0,u-p),max(0,vv-p),min(w,u+ww+p),min(h,vv+hh+p))))
                if any(iou(box,q)>.85 for q in boxes):continue
                boxes.append(box)
        if len(boxes)>20:raise ValueError('Ambiguous spatial object proposals')
        out=[]
        for box in boxes:
            u,vv,U,V=box;ps=[float(np.quantile(p[vv:V,u:U],.9)) for p in parts]
            if min(ps)<.025:continue
            score=self.memory._score(self.name,unit(self.memory.encoder.embed(image[vv:V,u:U])))
            out.append({'box':box,'score':score+2*min(ps),'crop_score':score,'parts':ps})
        # Prefer the full extent when a smaller match is contained in a supported larger candidate.
        out.sort(key=lambda r:-(r['box'][2]-r['box'][0])*(r['box'][3]-r['box'][1]))
        kept=[]
        for r in out:
            if not any(contains(q['box'],r['box'])>=.85 for q in kept):kept.append(r)
        return sorted(kept,key=lambda r:-r['score'])

    def calibrate(self,positive,negative):
        self.policy=None
        if not 3<=len(positive)<=32 or not 3<=len(negative)<=64:raise ValueError('Need separate localization calibration frames')
        good=[];bad=[]
        for image,box in positive:
            if len(box)!=4 or not 0<=box[0]<box[2]<=image.shape[1] or not 0<=box[1]<box[3]<=image.shape[0]:raise ValueError('Invalid calibration box')
            candidates=self.candidates(image);correct=[r['score'] for r in candidates if iou(r['box'],box)>=.5]
            if not correct:raise ValueError('Localization calibration missed target extent')
            good.append(max(correct));bad.extend(r['score'] for r in candidates if iou(r['box'],box)<.5)
        for image in negative:bad.extend(r['score'] for r in self.candidates(image))
        if not bad:raise ValueError('Calibration needs measurable competing proposals')
        low=min(good);high=max(bad)
        if low-high<.06:raise ValueError('Localization calibration not separable')
        self.policy={'threshold':(low+high)/2,'positive_floor':low,'negative_ceiling':high}
        return dict(self.policy)

    def query_detail(self,image):
        """Distinguish absent evidence from competing calibrated proposals.
        Only absent evidence may be considered for bounded bracket recovery.
        """
        if self.policy is None:return None,'uncalibrated'
        r=self.candidates(image);passed=[x for x in r if x['score']>=self.policy['threshold']]
        if not passed:return None,'missing'
        if any(iou(passed[0]['box'],x['box'])<.5 for x in passed[1:]):return None,'ambiguous'
        return dict(passed[0],object=self.name,threshold=self.policy['threshold']),'detected'

    def query(self,image):
        return self.query_detail(image)[0]


def locate_shot(frames,locator,*,cancel=lambda:None):
    """Conservative automatic ROI proposal; no extrapolation or cut recovery.

    A stable union is returned only after every frame is located. A downstream
    independently calibrated crop identity/matte gate is still mandatory.
    """
    if not 2<=len(frames)<=120:raise ValueError('Object shot must contain 2–120 frames')
    shape=frames[0].shape
    if len(shape)!=3 or shape[2]!=3 or min(shape[:2])<32 or max(shape[:2])>1920 or len(frames)*shape[0]*shape[1]>32_000_000:raise ValueError('Invalid or excessive localization shot size')
    if locator.policy is None:raise ValueError('Calibrate full-frame object localization first')
    h,w=shape[:2];rows=[];previous=None;old=None
    for i,frame in enumerate(frames):
        cancel()
        if frame.shape!=shape or frame.dtype!=np.uint8:raise ValueError('Object shot dimensions changed')
        gray=cv.cvtColor(cv.resize(frame,(96,54),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
        if old is not None and np.mean(cv.absdiff(old,gray))/255>.18:raise ValueError('Object shot cut')
        r=locator.query(frame)
        if r is None or r['object']!=locator.name:raise ValueError('Automatic localization rejected frame')
        box=r['box']
        if previous is not None and iou(previous,box)<.5:raise ValueError('Automatic localization lost continuity')
        rows.append(dict(r,frame=i));previous=box;old=gray
    x,y=min(r['box'][0] for r in rows),min(r['box'][1] for r in rows)
    X,Y=max(r['box'][2] for r in rows),max(r['box'][3] for r in rows)
    pad=max(8,round(.05*max(X-x,Y-y)))
    box=(max(0,x-pad),max(0,y-pad),min(w,X+pad),min(h,Y+pad))
    if (box[2]-box[0])*(box[3]-box[1])>.65*w*h:raise ValueError('Automatic localization union too broad')
    return box,rows
