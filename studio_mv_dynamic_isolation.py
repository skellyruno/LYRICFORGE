"""Opt-in per-frame crop isolation and bounded, bracketed detection recovery.

Every output is a fresh learned matte with calibrated part recognition. A
brief localization miss can be proposed by two verified neighboring mattes;
flow alone never authorizes a character. No extrapolation, cut bridging,
missing-body reconstruction, or per-frame recentering in the output.
"""
import cv2 as cv
import numpy as np
from studio_mv_object_locator import iou
from studio_mv_part_crop_memory import PartCropMemory
from studio_mv_keymattes import _flow, _transport, _check


def _bbox(mask):
    x,y,w,h=cv.boundingRect((mask>=.5).astype(np.uint8))
    if not w or not h:raise ValueError('Empty dynamic object support')
    return x,y,x+w,y+h


def _pad(box,w,h,amount):
    x,y,X,Y=box;p=max(8,round(amount*max(X-x,Y-y)))
    return max(0,x-p),max(0,y-p),min(w,X+p),min(h,Y+p)


def _overlap(a,b):
    a,b=a>=.5,b>=.5
    return float(np.count_nonzero(a&b)/max(1,np.count_nonzero(a|b)))


def dynamic_masks(frames,locator,matte,*,memory,object_name,max_gap=3,cancel=lambda:None):
    if not isinstance(memory,PartCropMemory) or object_name not in memory.policy or locator.name!=object_name or locator.policy is None:
        raise ValueError('Calibrate both fictional-object location and crop first')
    if type(max_gap) is not int or not 0<=max_gap<=3 or not 2<=len(frames)<=120:
        raise ValueError('Dynamic isolation needs 2–120 frames and at most three bracketed misses')
    shape=frames[0].shape;n=len(frames)
    if len(shape)!=3 or shape[2]!=3 or min(shape[:2])<32 or max(shape[:2])>1920 or n*shape[0]*shape[1]>32_000_000:
        raise ValueError('Invalid or excessive dynamic shot size')
    h,w=shape[:2];scale=min(1.,320/max(h,w));size=(round(w*scale),round(h*scale));gray=[]
    for f in frames:
        cancel()
        if f.shape!=shape or f.dtype!=np.uint8:raise ValueError('Dynamic shot dimensions changed')
        g=cv.cvtColor(cv.resize(f,size,interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
        if gray and np.mean(cv.absdiff(cv.resize(gray[-1],(96,54)),cv.resize(g,(96,54))))/255>.18:raise ValueError('Dynamic object shot cut')
        gray.append(g)
    detections=[]
    for f in frames:
        cancel();q,status=locator.query_detail(f)
        if status not in ('detected','missing') or (q is None)!=(status=='missing'):
            raise ValueError('Dynamic object localization ambiguous or uncalibrated')
        if q is not None:
            box=q.get('box')
            if q.get('object')!=object_name or not np.isfinite(q.get('score',np.nan)) or q['score']<locator.policy['threshold'] or not isinstance(box,(tuple,list)) or len(box)!=4 or any(type(v) is not int for v in box) or not 0<=box[0]<box[2]<=w or not 0<=box[1]<box[3]<=h:raise ValueError('Invalid dynamic localization')
        detections.append(q)
    if detections[0] is None or detections[-1] is None:raise ValueError('Dynamic shot needs verified first and last location')
    known=[i for i,r in enumerate(detections) if r is not None]
    if any(b-a-1>max_gap for a,b in zip(known,known[1:])):raise ValueError('Dynamic location gap exceeds recovery budget')
    masks=[None]*n;rows=[None]*n;small=[None]*n
    def fresh(i,box,score,method):
        cancel();x,y,X,Y=_pad(box,w,h,.18)
        crop=frames[i][y:Y,x:X]
        if min(crop.shape[:2])<32 or crop.shape[0]*crop.shape[1]>.85*w*h:raise ValueError('Dynamic crop is too small or too broad')
        mask,report,_=matte.predict(crop,require_complete=True)
        match=memory.query_matte(crop,mask,(box[0]-x,box[1]-y,box[2]-x,box[3]-y))
        if match is None or match['object']!=object_name:raise ValueError('Dynamic fresh matte recognition rejected')
        full=np.zeros((h,w),np.float32);full[y:Y,x:X]=mask;_check(full>=.5,True)
        masks[i]=full;small[i]=cv.resize(full,size,interpolation=cv.INTER_AREA)
        rows[i]=dict(report,frame=i,object_score=float(match['score']),location_method=method,location_score=score,proposal=list(box),source_crop=[x,y,X,Y])
    for i in known:
        q=detections[i];fresh(i,q['box'],float(q['score']),'detected')
    for a,b in zip(known,known[1:]):
        if b-a==1:continue
        forward={a:small[a]};reverse={b:small[b]};trust=[]
        for i in range(a+1,b+1):
            cancel();forward[i],score=_transport(forward[i-1],_flow(gray[i-1],gray[i]));trust.append(score)
        for i in range(b-1,a-1,-1):
            cancel();reverse[i],score=_transport(reverse[i+1],_flow(gray[i+1],gray[i]));trust.append(score)
        if min(trust)<.75:raise ValueError('Bracketed object flow unreliable')
        for i in range(a,b+1):
            if _overlap(forward[i],reverse[i])<.72:raise ValueError('Bracketed object endpoints disagree')
        for i in range(a+1,b):
            # Proposal only. It cannot substitute for fresh matte and crop evidence.
            union=cv.resize(np.maximum(forward[i],reverse[i]),(w,h),interpolation=cv.INTER_LINEAR)
            box=_pad(_bbox(union),w,h,.10)
            fresh(i,box,None,'bracketed')
            agreement=min(_overlap(small[i],forward[i]),_overlap(small[i],reverse[i]))
            if agreement<.75:raise ValueError('Fresh recovered matte disagrees with both-sided support')
            rows[i].update(bracket_agreement=agreement,bracket_flow=min(trust))
    for i in range(1,n):
        cancel();moved,score=_transport(small[i-1],_flow(gray[i-1],gray[i]));agreement=_overlap(moved,small[i])
        if score<.65 or agreement<.65:raise ValueError('Dynamic object shot continuity lost')
        rows[i].update(flow_consistency=score,mask_agreement=agreement)
    return masks,rows
