"""Crop propagation using independently checked optical flow; no synthetic landmarks."""
import numpy as np

def propagate(previous,current,row):
    import cv2 as cv
    H,W=previous.shape[:2]
    if current.shape!=previous.shape or 'crop' not in row:return None
    x,y,w,h=row['region'];mask=np.zeros((H,W),np.uint8)
    mask[max(0,int((y-.02)*H)):min(H,int((y+h+.02)*H)),max(0,int((x-.02)*W)):min(W,int((x+w+.02)*W))]=255
    a=cv.cvtColor(previous,cv.COLOR_BGR2GRAY);b=cv.cvtColor(current,cv.COLOR_BGR2GRAY)
    pts=cv.goodFeaturesToTrack(a,100,.008,4,mask=mask)
    if pts is None or len(pts)<8:return None
    opts=dict(winSize=(21,21),maxLevel=3)
    q,st,_=cv.calcOpticalFlowPyrLK(a,b,pts,None,**opts)
    if q is None or st is None:return None
    back,st2,_=cv.calcOpticalFlowPyrLK(b,a,q,None,**opts)
    if back is None or st2 is None:return None
    good=(st.ravel()==1)&(st2.ravel()==1)&(np.linalg.norm(back[:,0]-pts[:,0],axis=1)<1.4)
    if good.sum()<8:return None
    m,inside=cv.estimateAffinePartial2D(pts[good,0],q[good,0],method=cv.RANSAC,ransacReprojThreshold=2.5)
    if m is None or inside is None or inside.mean()<.65 or not np.isfinite(m).all():return None
    scale=np.hypot(m[0,0],m[1,0]);angle=abs(np.arctan2(m[1,0],m[0,0]))
    if not .80<=scale<=1.25 or angle>.35:return None
    crop=row['crop'].copy();points=crop[:-1].reshape(-1,2)
    points[:]=points@m[:,:2].T+m[:,2]
    lo=np.minimum(points[0],points[1]);hi=np.maximum(points[0],points[1]);points[0]=lo;points[1]=hi
    if np.linalg.norm(points[1]-points[0])<4 or np.max(np.abs(points))>3*max(W,H):return None
    return crop

def detect_continuous(model,frame,kind,previous,last_row,region,index):
    from studio_performer import choose,overlap
    refresh=index%5==0 or last_row is None
    if refresh:
        current=choose(model.detect(frame,kind),region)
        if current is not None:return current,'detector'
    if last_row is not None and previous is not None and hasattr(model,'pose') and last_row.get('crop_age',0)<7:
        crop=propagate(previous,frame,last_row)
        if crop is not None:
            candidate=choose(model.detect(frame,kind,prior=crop),region)
            if candidate is not None and overlap(candidate['region'],last_row['region'])>=.25:
                candidate['crop_age']=last_row.get('crop_age',0)+1
                return candidate,'crop'
    if not refresh:
        current=choose(model.detect(frame,kind),region)
        if current is not None:return current,'detector'
    return None,'missing'

def encode_subject_mask(mask,points,valid):
    """Require the selected pose's mask to overlap its torso and encode it.
    Do not substitute an all-person or predicted mask on detection failure.
    """
    import cv2 as cv
    if mask is None or mask.ndim!=2 or not mask.size:return None
    h,w=mask.shape;binary=(mask>127).astype(np.uint8)*255
    anchors=[i for i in (11,12,23,24) if valid[i]]
    if len(anchors)<3:return None
    xy=points[anchors,:2].mean(0);cx,cy=np.rint(xy).astype(int)
    if not(0<=cx<w and 0<=cy<h):return None
    radius=max(2,round(min(w,h)*.025));local=binary[max(0,cy-radius):min(h,cy+radius+1),max(0,cx-radius):min(w,cx+radius+1)]
    if np.mean(local>0)<.25 or not .003<=np.mean(binary>0)<=.85:return None
    ok,data=cv.imencode('.png',binary,[cv.IMWRITE_PNG_COMPRESSION,3]);return data.tobytes() if ok else None

def subject_matte(encoded,width,height):
    import cv2 as cv
    if encoded is None:return None
    mask=cv.imdecode(np.frombuffer(encoded,np.uint8),cv.IMREAD_GRAYSCALE)
    if mask is None or not mask.size:return None
    mask=cv.resize(mask.astype(np.float32)/255,(width,height),interpolation=cv.INTER_LINEAR)
    # Subtle edge feather, not depth reconstruction or a physical shadow.
    return cv.GaussianBlur(mask,(0,0),max(.7,min(width,height)/720)).clip(0,1)
