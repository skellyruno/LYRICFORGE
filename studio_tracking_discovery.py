"""Local, bounded tracking-region discovery. Proposals, never identity recognition.
Person/head detections use OpenCV's bundled classifiers; moving and surface
candidates are geometric proposals, not semantic object/plane classifications.
"""
KINDS={'performer','moving','surface'}

def _rect(x,y,w,h,W,H):
    # Pad small detections to the minimum trackable rectangle.
    w=min(W,max(.10*W,w));h=min(H,max(.10*H,h))
    x=max(0,min(W-w,x));y=max(0,min(H-h,y))
    a,b,c,d=round(x/W,6),round(y/H,6),round(w/W,6),round(h/H,6)
    return [a,b,min(c,round(1-a,6)),min(d,round(1-b,6))]

def _iou(a,b):
    x,y,w,h=a;u,v,p,q=b
    intersection=max(0,min(x+w,u+p)-max(x,u))*max(0,min(y+h,v+q)-max(y,v))
    return intersection/max(1e-9,w*h+p*q-intersection)

def propose(image,kind,following=None):
    if kind not in KINDS:raise ValueError('Unsupported discovery target')
    try:
        import cv2
        import numpy as np
    except ImportError as exc:raise RuntimeError('Automatic region discovery requires optional OpenCV') from exc
    def decode(raw):
        result=cv2.imdecode(np.frombuffer(raw,dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
        if result is None or max(result.shape)>1920:raise ValueError('Invalid discovery frame')
        H,W=result.shape;scale=min(1.,640/max(H,W))
        return cv2.resize(result,(max(2,round(W*scale)),max(2,round(H*scale))),interpolation=cv2.INTER_AREA)
    frame=decode(image);H,W=frame.shape
    pts=cv2.goodFeaturesToTrack(frame,maxCorners=600,qualityLevel=.008,minDistance=5,blockSize=5)
    if pts is None or len(pts)<20:return []
    points=pts[:,0];raw=[]
    def add(x,y,w,h,label,motion=None):
        r=_rect(x,y,w,h,W,H);a,b,c,d=r
        mask=(points[:,0]>=a*W)&(points[:,0]<(a+c)*W)&(points[:,1]>=b*H)&(points[:,1]<(b+d)*H)
        if mask.sum()<20:return
        p=points[mask]
        hull=cv2.contourArea(cv2.convexHull(p))
        spread=hull/max(1.,c*d*W*H)
        if spread<.10:return
        # Favor distributed texture, occupied cells and centered support over a
        # large window padded with empty space. Scores are ranking only.
        local=(p-np.array([a*W,b*H]))/np.array([c*W,d*H])
        bins=np.clip((local*4).astype(int),0,3)
        occupancy=len(set(map(tuple,bins)))/16
        balance=max(0.,1.-float(np.linalg.norm(local.mean(axis=0)-.5))*2)
        density=min(1.,len(p)*.032/(c*d*W*H/1000))
        texture=.25*min(1.,len(p)/75)+.25*min(1.,spread/.70)+.25*occupancy+.15*balance+.10*density
        score=texture if motion is None else .45*texture+.55*motion
        raw.append({'region':r,'label':label,'score':round(float(score),3),'features':int(len(p))})
    if kind=='performer':
        hog=cv2.HOGDescriptor();hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
        if W>=64 and H>=128:
            boxes,weights=hog.detectMultiScale(frame,winStride=(8,8),padding=(8,8),scale=1.08)
            for (x,y,w,h),weight in zip(boxes,weights):
                if float(weight)>=.35:add(x,y,w,h,'Person candidate')
        face=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml')
        if not face.empty():
            for x,y,w,h in face.detectMultiScale(frame,scaleFactor=1.12,minNeighbors=5,minSize=(30,30)):
                add(x-.20*w,y-.20*h,1.40*w,1.40*h,'Head candidate')
    else:
        residual=None
        if kind=='moving':
            if following is None:return []
            nxt=decode(following)
            if nxt.shape!=frame.shape:return []
            q,st,_=cv2.calcOpticalFlowPyrLK(frame,nxt,pts,None,winSize=(21,21),maxLevel=3)
            if q is None or st is None:return []
            back,st2,_=cv2.calcOpticalFlowPyrLK(nxt,frame,q,None,winSize=(21,21),maxLevel=3)
            if back is None or st2 is None:return []
            good=(st[:,0]==1)&(st2[:,0]==1)&(np.linalg.norm(back[:,0]-points,axis=1)<1.2)
            if good.sum()<30:return []
            M,inliers=cv2.estimateAffinePartial2D(points[good],q[:,0][good],method=cv2.RANSAC,ransacReprojThreshold=1.5)
            if M is None or inliers is None or inliers.mean()<.35:return []
            residual=np.zeros(len(points));residual[good]=np.linalg.norm(q[:,0][good]-(points[good]@M[:,:2].T+M[:,2]),axis=1)
            # A global pan alone is not evidence of an independently moving object.
            if (residual>2.0).sum()<8:return []
        for cw,ch in ((.26,.26),(.40,.34),(.58,.48)):
            for x in np.linspace(0,1-cw,6):
                for y in np.linspace(0,1-ch,5):
                    motion=None
                    if residual is not None:
                        mask=(points[:,0]>=x*W)&(points[:,0]<(x+cw)*W)&(points[:,1]>=y*H)&(points[:,1]<(y+ch)*H)
                        if mask.sum()<20:continue
                        moving=residual[mask]>2.
                        if moving.sum()<8 or moving.mean()<.28:continue
                        motion=min(1.,float(moving.mean())*1.5)
                    add(x*W,y*H,cw*W,ch*H,'Moving detail candidate' if residual is not None else 'Textured surface candidate',motion)
    selected=[]
    for row in sorted(raw,key=lambda r:(-r['score'],r['region'])):
        if any(_iou(row['region'],r['region'])>.38 for r in selected):continue
        selected.append(row)
        if len(selected)==5:break
    return selected
