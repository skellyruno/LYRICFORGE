"""Optional local body/hand landmark and person-matte inference.
Landmark z is model-relative, not a reconstructed scene depth map.
Track identifiers are short-lived spatial associations, not identity recognition.
"""
from pathlib import Path
import math
import numpy as np
from studio_performer_models import configured,verify

class Performer:
    def __init__(self,root=None,*,body=False,hands=False,mask=False):
        import cv2
        self.cv=cv2;self.root=Path(root) if root else configured()
        self.person=self.pose=self.palm=self.hand=self.seg=None
        if body:
            from third_party.performer_zoo.mp_persondet import MPPersonDet
            from third_party.performer_zoo.mp_pose import MPPose
            self.person=MPPersonDet(str(verify(self.root,'person')),scoreThreshold=.55,topK=128)
            self.pose=MPPose(str(verify(self.root,'pose')),confThreshold=.65)
        if hands:
            from third_party.performer_zoo.mp_palmdet import MPPalmDet
            from third_party.performer_zoo.mp_handpose import MPHandPose
            self.palm=MPPalmDet(str(verify(self.root,'palm')),scoreThreshold=.55,topK=128)
            self.hand=MPHandPose(str(verify(self.root,'hand')),confThreshold=.75)
        if mask:self.seg=cv2.dnn.readNet(str(verify(self.root,'mask')))

    def probability(self,frame):
        cv=self.cv
        if self.seg is None:raise RuntimeError('Person matte model is not loaded')
        if frame.ndim!=3 or frame.shape[2]!=3:raise ValueError('Invalid performer frame')
        rgb=cv.cvtColor(cv.resize(frame,(192,192),interpolation=cv.INTER_AREA),cv.COLOR_BGR2RGB)
        blob=cv.dnn.blobFromImage(rgb.astype(np.float32)/127.5-1)
        self.seg.setInput(blob);out=np.asarray(self.seg.forward(),dtype=np.float32)
        if out.ndim!=4 or out.shape[:2]!=(1,2) or not np.isfinite(out).all():raise RuntimeError('Invalid person segmentation output')
        p=out[0]
        if p.min()<0 or p.max()>1.0001 or np.mean(np.abs(p.sum(0)-1))>.01:
            p=np.exp(p-p.max(0,keepdims=True));p/=p.sum(0,keepdims=True)
        return cv.resize(p[1],(frame.shape[1],frame.shape[0]),interpolation=cv.INTER_LINEAR).clip(0,1)

    def detect(self,frame,kind,prior=None,enhance=True):
        cv=self.cv;H,W=frame.shape[:2];rows=[]
        if kind not in ('pose','hand'):raise ValueError('Unknown performer target')
        detector,estimator=(self.person,self.pose) if kind=='pose' else (self.palm,self.hand)
        if detector is None:raise RuntimeError('Requested performer model is not loaded')
        candidates=detector.infer(frame) if prior is None else [prior]
        for candidate in sorted(candidates,key=lambda r:-r[-1])[:3]:
            try:
                raw=estimator.infer(frame,candidate.copy())
            except (cv.error,ValueError,OverflowError):continue
            if raw is None:continue
            if kind=='pose':
                pts=np.array(raw[1][:33,:3],dtype=np.float32);valid=np.minimum(raw[1][:33,3],raw[1][:33,4])>=.60;conf=float(raw[-1])
                anchors=(11,12,23,24)
            else:
                pts=np.array(raw[4:67],dtype=np.float32).reshape(21,3);valid=np.ones(21,dtype=bool);conf=float(raw[-1]);anchors=(0,5,9,13,17)
            if not np.isfinite(pts).all() or not math.isfinite(conf):continue
            valid &= (pts[:,0]>=0)&(pts[:,0]<W)&(pts[:,1]>=0)&(pts[:,1]<H)
            if valid.sum()<(6 if kind=='pose' else 10) or sum(valid[i] for i in anchors)<3:continue
            selected=pts[valid,:2];lo=selected.min(0);hi=selected.max(0)
            if np.min(hi-lo)<5:continue
            from studio_tracking_discovery import _rect
            region=_rect(float(lo[0]),float(lo[1]),float(hi[0]-lo[0]),float(hi[1]-lo[1]),W,H)
            # Retain the per-pose mask only in the current observation; the
            # track stores a compressed mask only when explicitly requested.
            row=dict(region=region,points=pts,valid=valid,anchors=anchors,confidence=conf,crop=candidate.copy())
            if kind=='pose' and raw[3].shape==(H,W):row['pose_mask']=raw[3]
            rows.append(row)
        if not rows and enhance and float(cv.cvtColor(frame,cv.COLOR_BGR2GRAY).mean())<65:
            # A bounded exposure lift for detection only; never modify output footage.
            lut=np.rint(255*(np.arange(256)/255)**.65).astype(np.uint8)
            return self.detect(cv.LUT(frame,lut),kind,prior=prior,enhance=False)
        return rows

class TemporalMatte:
    """Motion-compensated temporal blending only at uncertain mask edges."""
    def __init__(self,model):self.model=model;self.prev=None;self.gray=None
    def update(self,frame):
        cv=self.model.cv;H,W=frame.shape[:2]
        p=self.model.probability(frame)
        # Work at bounded analysis resolution; strong current predictions win.
        scale=min(1,320/max(W,H));w,h=max(2,round(W*scale)),max(2,round(H*scale))
        gray=cv.cvtColor(cv.resize(frame,(w,h)),cv.COLOR_BGR2GRAY)
        small=cv.resize(p,(w,h))
        if self.prev is not None and self.gray.shape==gray.shape:
            diff=np.mean(np.abs(gray.astype(np.float32)-self.gray))/255
            if diff<.20:
                # Forward/backward flow agreement and photometric consistency
                # stop the previous matte from leaking across motion boundaries.
                flow=cv.calcOpticalFlowFarneback(gray,self.gray,None,.5,3,15,3,5,1.2,0)
                forward=cv.calcOpticalFlowFarneback(self.gray,gray,None,.5,3,15,3,5,1.2,0)
                xx,yy=np.meshgrid(np.arange(w,dtype=np.float32),np.arange(h,dtype=np.float32))
                mx,my=xx+flow[:,:,0],yy+flow[:,:,1]
                prior=cv.remap(self.prev,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
                inverse=cv.remap(forward,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
                old_gray=cv.remap(self.gray,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
                consistent=(np.linalg.norm(flow+inverse,axis=2)<1.5)&(np.abs(gray.astype(np.float32)-old_gray)<24)&(mx>=0)&(mx<w-1)&(my>=0)&(my<h-1)
                uncertain=(small>.25)&(small<.75)&consistent
                small[uncertain]=.75*small[uncertain]+.25*prior[uncertain]
        self.gray=gray;self.prev=small
        mask=cv.resize(small,(W,H),interpolation=cv.INTER_LINEAR)
        # Smoothstep is a soft compositor matte, not a binary identity mask.
        x=np.clip((mask-.25)/.5,0,1);return x*x*(3-2*x),float(np.mean(mask>.5))

def overlap(a,b):
    x,y,w,h=a;u,v,p,q=b
    inter=max(0,min(x+w,u+p)-max(x,u))*max(0,min(y+h,v+q)-max(y,v))
    return inter/max(1e-9,w*h+p*q-inter)

def choose(rows,region):
    ranked=sorted(((overlap(r['region'],region),r) for r in rows),key=lambda x:-x[0])
    if not ranked or ranked[0][0]<.10:return None
    if len(ranked)>1 and ranked[1][0]>.15 and ranked[0][0]-ranked[1][0]<.08:return None
    return ranked[0][1]

def track(path,start,seconds,region,*,mode,model=None,cancel=lambda:None,include_matte=False):
    import cv2
    if mode not in ('pose','hand') or not(math.isfinite(start) and start>=0 and .2<=seconds<=30):raise ValueError('Invalid performer tracking range')
    if include_matte and mode!='pose':raise ValueError('Selected performer matte requires a body anchor')
    model=model or Performer(body=mode=='pose',hands=mode=='hand')
    cap=cv2.VideoCapture(str(Path(path).resolve(strict=True)))
    try:
        fps=float(cap.get(cv2.CAP_PROP_FPS));first=round(start*fps);n=round(seconds*fps)
        if not cap.isOpened() or not 1<=fps<=60 or n>1800:raise ValueError('Invalid performer shot clock')
        cap.set(cv2.CAP_PROP_POS_FRAMES,first)
        rows=[];initial=None;last=None;gap=hidden=rec=0;current_region=list(region);previous=None;previous_frame=None;last_row=None;crop_frames=0
        from studio_performer_continuity import detect_continuous
        for i in range(n):
            cancel();ok,frame=cap.read()
            if not ok:raise ValueError('Incomplete performer footage')
            H,W=frame.shape[:2];scale=min(1,640/max(W,H))
            frame=cv2.resize(frame,(round(W*scale),round(H*scale)));H,W=frame.shape[:2]
            # Refuse large abrupt content changes; spatial overlap alone cannot
            # establish continuity across a picture cut.
            thumbnail=cv2.resize(frame,(96,54)).astype(np.float32)
            if previous is not None and np.mean(np.abs(thumbnail-previous))/255>.45:raise ValueError('Possible picture cut in performer track')
            previous=thumbnail
            current,source=detect_continuous(model,frame,mode,previous_frame,last_row,current_region,i)
            previous_frame=frame
            m=None;error=0.;count=0;conf=0.
            if current is not None:
                if initial is None:
                    if i:raise ValueError('No initial performer anchor')
                    initial=current;last=np.eye(3);m=last;count=int(current['valid'].sum());conf=current['confidence']
                else:
                    indices=[j for j in initial['anchors'] if initial['valid'][j] and current['valid'][j]]
                    if len(indices)>=3:
                        a=initial['points'][indices,:2];b=current['points'][indices,:2]
                        transform,inside=cv2.estimateAffinePartial2D(a,b,method=cv2.RANSAC,ransacReprojThreshold=max(3.,min(W,H)*.035))
                        if transform is not None and inside is not None:
                            inside=inside.ravel().astype(bool);count=int(inside.sum());candidate=np.vstack([transform,[0,0,1]])
                            error=float(np.median(np.linalg.norm(a[inside]@transform[:,:2].T+transform[:,2]-b[inside],axis=1))) if count else 1e6
                            size=float(np.hypot(transform[0,0],transform[1,0]))
                            if count>=3 and .35<=size<=3. and error<=min(W,H)*.035 and np.isfinite(candidate).all():
                                m=candidate;conf=min(current['confidence'],count/len(indices))
            if m is None:
                if initial is None:raise ValueError('No reliable performer anchor in first frame')
                gap+=1;hidden+=1
                if gap>max(2,round(fps*.4)) or hidden>max(2,n//5):raise ValueError('Performer track lost; choose a shorter shot or another anchor')
                m=last;visible=False;last_row=None
            else:
                if gap:rec+=1
                gap=0;last=m;current_region=current['region'];visible=True;last_row=current
                crop_frames+=int(source=='crop')
            norm=np.diag([1/W,1/H,1.]);inv=np.diag([W,H,1.])
            row={'frame':i,'seconds':i/fps,'matrix':(norm@m@inv).tolist(),'inliers':count,'confidence':conf,'error_px':error,'visible':visible}
            if visible:
                if include_matte:
                    from studio_performer_continuity import encode_subject_mask
                    row['subject_matte']=encode_subject_mask(current.get('pose_mask'),current['points'],current['valid'])
                row['landmarks']=[[round(float(p[0]/W),5),round(float(p[1]/H),5),round(float(p[2]/max(W,H)),5),bool(v)] for p,v in zip(current['points'],current['valid'])]
            rows.append(row)
        if gap:raise ValueError('Performer anchor unresolved at end of shot')
        return {'scope':'Local body or hand landmarks; spatial association, not identity or scene depth','mode':mode,'fps':fps,'width':W,'height':H,'source_first_frame':first,'frames':rows,'hidden_frames':hidden,'reacquisitions':rec,'crop_frames':crop_frames}
    finally:cap.release()
