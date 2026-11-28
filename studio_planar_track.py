"""Bounded local feature tracking for documentary graphics. No 3D reconstruction.
The caller selects a region on a real shot; low-confidence tracks fail closed.
OpenCV is an optional development dependency, imported only on use.
"""
import math
from pathlib import Path
import time
import numpy as np


def track(path, start, seconds, region, *, cancel=lambda:None):
    import cv2
    if not (math.isfinite(start) and start>=0 and math.isfinite(seconds) and 1<=seconds<=12):
        raise ValueError('Track a 1–12 second shot')
    if len(region)!=4 or not all(math.isfinite(x) for x in region):raise ValueError('Invalid normalized region')
    x,y,w,h=region
    if min(x,y)<0 or min(w,h)<.10 or x+w>1 or y+h>1:raise ValueError('Invalid normalized region')
    cap=cv2.VideoCapture(str(Path(path).resolve(strict=True)))
    began=time.monotonic()
    try:
        fps=float(cap.get(cv2.CAP_PROP_FPS))
        if not cap.isOpened() or not 1<=fps<=120:raise ValueError('Unreadable footage')
        first=round(start*fps);count=round(seconds*fps);cap.set(cv2.CAP_PROP_POS_FRAMES,first)
        def gray():
            cancel();ok,frame=cap.read()
            if not ok:raise ValueError('Incomplete shot decode')
            hh,ww=frame.shape[:2];scale=min(1.,960/ww);size=(round(ww*scale),round(hh*scale))
            return cv2.cvtColor(cv2.resize(frame,size,interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
        prev=gray();H,W=prev.shape
        mask=np.zeros_like(prev);mask[round(y*H):round((y+h)*H),round(x*W):round((x+w)*W)]=255
        p=cv2.goodFeaturesToTrack(prev,maxCorners=240,qualityLevel=.01,minDistance=7,mask=mask,blockSize=5)
        if p is None or len(p)<20:raise ValueError('Insufficient texture for a stable track')
        original=p.copy();n0=len(p);rows=[{'frame':0,'seconds':0.,'matrix':[[1.,0.,0.],[0.,1.,0.]],'inliers':n0,'confidence':1.,'error_px':0.}]
        lk=dict(winSize=(23,23),maxLevel=3,criteria=(cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT,30,.01))
        for i in range(1,count):
            curr=gray();q,st,_=cv2.calcOpticalFlowPyrLK(prev,curr,p,None,**lk)
            if q is None or st is None:raise ValueError(f'Track lost at frame {i}')
            back,st2,_=cv2.calcOpticalFlowPyrLK(curr,prev,q,None,**lk)
            if back is None or st2 is None:raise ValueError(f'Track lost at frame {i}')
            good=(st[:,0]==1)&(st2[:,0]==1)&(np.linalg.norm(back[:,0]-p[:,0],axis=1)<1.0)
            good &= (q[:,0,0]>=0)&(q[:,0,0]<W)&(q[:,0,1]>=0)&(q[:,0,1]<H)
            p=q[good];original=original[good];prev=curr
            if len(p)<12:raise ValueError(f'Track lost at frame {i}')
            M,inside=cv2.estimateAffinePartial2D(original,p,method=cv2.RANSAC,ransacReprojThreshold=2.,maxIters=2000,confidence=.99,refineIters=10)
            if M is None or inside is None or not np.isfinite(M).all():raise ValueError(f'Track lost at frame {i}')
            inside=inside[:,0].astype(bool);pred=original[:,0]@M[:,:2].T+M[:,2];error=float(np.median(np.linalg.norm(pred[inside]-p[:,0][inside],axis=1))) if inside.any() else math.inf
            confidence=float(inside.mean())
            scale=float(np.hypot(M[0,0],M[1,0]))
            # Prevent plausible-looking but unstable graphics after an occlusion/cut.
            if inside.sum()<12 or confidence<.65 or error>1.5 or not .65<=scale<=1.5:
                raise ValueError(f'Low-confidence tracking at frame {i}')
            matrix=M.copy();matrix[0,1]*=H/W;matrix[1,0]*=W/H;matrix[0,2]/=W;matrix[1,2]/=H
            rows.append({'frame':i,'seconds':i/fps,'matrix':matrix.tolist(),'inliers':int(inside.sum()),'confidence':confidence,'error_px':error})
        return {'scope':'2D similarity transform from selected feature region, not object identity or 3D reconstruction','fps':fps,'width':W,'height':H,'source_first_frame':first,'frames':rows,'seconds':time.monotonic()-began}
    finally:cap.release()
