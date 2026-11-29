"""Bounded local feature tracking for documentary graphics. No 3D reconstruction.
The caller selects a region on a real shot; low-confidence tracks fail closed.
OpenCV is an optional development dependency, imported only on use.
"""
import math
from pathlib import Path
import time
import numpy as np


def track(path, start, seconds, region, *, mode='similarity', recover=False, cancel=lambda:None):
    import cv2
    if mode not in ('similarity','perspective'):raise ValueError('Unsupported tracking mode')
    if not (math.isfinite(start) and start>=0 and math.isfinite(seconds) and 0.2<=seconds<=30):
        raise ValueError('Track a 0.2–30 second shot')
    if len(region)!=4 or not all(math.isfinite(x) for x in region):raise ValueError('Invalid normalized region')
    x,y,w,h=region
    if min(x,y)<0 or min(w,h)<.10 or x+w>1.00000001 or y+h>1.00000001:raise ValueError('Invalid normalized region')
    cap=cv2.VideoCapture(str(Path(path).resolve(strict=True)))
    began=time.monotonic()
    try:
        fps=float(cap.get(cv2.CAP_PROP_FPS))
        if not cap.isOpened() or not 1<=fps<=120:raise ValueError('Unreadable footage')
        first=round(start*fps);count=round(seconds*fps)
        if count>3600:raise ValueError('Tracking frame budget exceeded')
        cap.set(cv2.CAP_PROP_POS_FRAMES,first)
        def gray():
            cancel();ok,frame=cap.read()
            if not ok:raise ValueError('Incomplete shot decode')
            hh,ww=frame.shape[:2];scale=min(1.,960/max(ww,hh));size=(round(ww*scale),round(hh*scale))
            return cv2.cvtColor(cv2.resize(frame,size,interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
        prev=gray();H,W=prev.shape
        mask=np.zeros_like(prev);mask[round(y*H):round((y+h)*H),round(x*W):round((x+w)*W)]=255
        p=cv2.goodFeaturesToTrack(prev,maxCorners=240,qualityLevel=.01,minDistance=7,mask=mask,blockSize=5)
        if p is None or len(p)<20:raise ValueError('Insufficient texture for a stable track')
        original=p.copy();anchors=p.copy();reference=prev.copy();n0=len(p);identity=np.eye(3) if mode=='perspective' else np.eye(2,3)
        rows=[{'frame':0,'seconds':0.,'matrix':identity.tolist(),'inliers':n0,'confidence':1.,'error_px':0.,'visible':True}]
        lk=dict(winSize=(23,23),maxLevel=3,criteria=(cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT,30,.01))
        corners=np.float32([[x*W,y*H],[(x+w)*W,y*H],[(x+w)*W,(y+h)*H],[x*W,(y+h)*H]]).reshape(-1,1,2)
        area=w*h*W*H; norm=np.diag([1/W,1/H,1.]); inv=np.diag([W,H,1.])
        last=np.eye(3);gap=0;hidden=0;recovered=0
        def flow(a,b,points,orig,guess=None):
            opts=dict(lk)
            if guess is not None:opts['flags']=cv2.OPTFLOW_USE_INITIAL_FLOW
            q,st,_=cv2.calcOpticalFlowPyrLK(a,b,points,guess,**opts)
            if q is None or st is None or not np.isfinite(q).all():raise ValueError('No forward features')
            back,st2,_=cv2.calcOpticalFlowPyrLK(b,a,q,None,**lk)
            if back is None or st2 is None:raise ValueError('No backward features')
            good=(st[:,0]==1)&(st2[:,0]==1)&(np.linalg.norm(back[:,0]-points[:,0],axis=1)<1.0)
            good &= (q[:,0,0]>=0)&(q[:,0,0]<W)&(q[:,0,1]>=0)&(q[:,0,1]<H)
            return q[good],orig[good]
        def fit(original,p):
            if len(p)<12:raise ValueError('Too few features')
            if mode=='perspective':
                M,inside=cv2.findHomography(original,p,cv2.RANSAC,2.,maxIters=2000,confidence=.99)
            else:
                affine,inside=cv2.estimateAffinePartial2D(original,p,method=cv2.RANSAC,ransacReprojThreshold=2.,maxIters=2000,confidence=.99,refineIters=10)
                M=None if affine is None else np.vstack([affine,[0,0,1]])
            if M is None or inside is None or not np.isfinite(M).all():raise ValueError('Invalid transform')
            inside=inside[:,0].astype(bool);pred=cv2.perspectiveTransform(original,M)[:,0];error=float(np.median(np.linalg.norm(pred[inside]-p[:,0][inside],axis=1))) if inside.any() else math.inf
            confidence=float(inside.mean());quad=cv2.perspectiveTransform(corners,M)
            scale=float(np.hypot(M[0,0],M[1,0])); ratio=abs(cv2.contourArea(quad))/area
            hull=cv2.convexHull(original[inside]) if inside.any() else None
            if inside.sum()<12 or inside.sum()<.30*n0 or confidence<.65 or error>1.5 or not .42<=ratio<=2.25 or not cv2.isContourConvex(quad) or not np.isfinite(quad).all() or np.max(np.abs(quad))>3*max(W,H) or (mode=='similarity' and not .65<=scale<=1.5) or (mode=='perspective' and (hull is None or cv2.contourArea(hull)<.10*area)):
                raise ValueError('Low-confidence tracking')
            if mode=='perspective':
                denom=corners[:,0]@M[2,:2]+M[2,2]
                if np.min(denom)*np.max(denom)<=0 or np.min(np.abs(denom))<.2*np.max(np.abs(denom)):raise ValueError('Unstable perspective')
            return M,inside,confidence,error
        def appearance(curr,M,points):
            # Require agreement with the original surface, not just a plausible
            # geometry on a new object. Compare local high-frequency structure.
            warped=cv2.warpPerspective(reference,M,(W,H))
            corrs=[]
            for xy in points[::max(1,len(points)//32),0]:
                xx,yy=map(int,np.round(xy))
                if not (6<=xx<W-6 and 6<=yy<H-6):continue
                a=warped[yy-5:yy+6,xx-5:xx+6].astype(np.float32);b=curr[yy-5:yy+6,xx-5:xx+6].astype(np.float32)
                a-=a.mean();b-=b.mean();den=float(np.linalg.norm(a)*np.linalg.norm(b))
                if den>100: corrs.append(float(np.sum(a*b)/den))
            return len(corrs)>=10 and np.median(corrs)>=.72 and np.mean(np.array(corrs)>=.55)>=.70
        for i in range(1,count):
            curr=gray()
            try:
                if gap:raise ValueError('Awaiting original surface')
                q,orig=flow(prev,curr,p,original)
                M,inside,confidence,error=fit(orig,q)
            except ValueError as exc:
                if not recover:raise ValueError(f'Track lost at frame {i}: {exc}') from exc
                try:
                    guess=cv2.perspectiveTransform(anchors,last)
                    q,orig=flow(reference,curr,anchors,anchors,guess)
                    M,inside,confidence,error=fit(orig,q)
                    old_quad=cv2.perspectiveTransform(corners,last)
                    new_quad=cv2.perspectiveTransform(corners,M)
                    if float(np.max(np.linalg.norm(new_quad-old_quad,axis=2)))>max(12.,min(W,H)*.035*(gap+1)) or not appearance(curr,M,q[inside]):
                        raise ValueError('Original anchor not verified')
                    recovered+=1;gap=0
                except ValueError as recovery_error:
                    gap+=1;hidden+=1
                    if gap>12 or hidden>max(12,count//10):raise ValueError(f'Track recovery failed at frame {i}') from recovery_error
                    matrix=norm@last@inv
                    if mode=='similarity':matrix=matrix[:2]
                    rows.append({'frame':i,'seconds':i/fps,'matrix':matrix.tolist(),'inliers':0,'confidence':0.,'error_px':0.,'visible':False})
                    continue
            p=q;original=orig;prev=curr;last=M
            matrix=norm@M@inv
            if mode=='similarity':matrix=matrix[:2]
            rows.append({'frame':i,'seconds':i/fps,'matrix':matrix.tolist(),'inliers':int(inside.sum()),'confidence':confidence,'error_px':error,'visible':True})
        if gap:raise ValueError('Tracking ends with an unresolved anchor')
        return {'scope':'2D selected feature region, not object identity or 3D reconstruction','mode':mode,'fps':fps,'width':W,'height':H,'source_first_frame':first,'frames':rows,'seconds':time.monotonic()-began,'hidden_frames':hidden,'reacquisitions':recovered}
    finally:cap.release()
