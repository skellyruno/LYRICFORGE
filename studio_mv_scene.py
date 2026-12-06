"""Experimental local scene primitives. Explicit assets/planes; never biometric identity.
Relative depth, 2D contact effects and visual-template retrieval are not 3D reconstruction.
"""
import math
import cv2 as cv
import numpy as np
from studio_mv_surreal import _image, _matte, ShotGate
from studio_mv_projection_ink import projected_ink


class SelectedMatte:
    """Fresh selected-subject masks remain authoritative; never fill missing frames."""
    def __init__(self,require_complete=False):
        self.gate=ShotGate();self.gray=None;self.alpha=None;self.require_complete=bool(require_complete);self.shape=None

    def update(self,frame,mask):
        if not self.gate.check(frame,mask):raise ValueError('Unstable selected shot')
        h,w=frame.shape[:2]
        if self.shape is not None and self.shape!=(h,w):
            self.gate.failed=True;raise ValueError('Source dimensions changed')
        self.shape=(h,w)
        if self.require_complete and any(np.any(edge>.5) for edge in (mask[0],mask[-1],mask[:,0],mask[:,-1])):
            self.gate.failed=True;raise ValueError('Subject touches source boundary')
        scale=min(1.,320/max(h,w));size=(round(w*scale),round(h*scale))
        gray=cv.cvtColor(cv.resize(frame,size),cv.COLOR_BGR2GRAY)
        a=mask.astype(np.float32);weight=np.zeros_like(a);prior=a
        if self.gray is not None and self.gray.shape==gray.shape:
            flow=cv.calcOpticalFlowFarneback(gray,self.gray,None,.5,3,15,3,5,1.2,0)
            rev=cv.calcOpticalFlowFarneback(self.gray,gray,None,.5,3,15,3,5,1.2,0)
            y,x=np.indices(gray.shape,dtype=np.float32);mx=x+flow[:,:,0];my=y+flow[:,:,1]
            back=cv.remap(rev,mx,my,cv.INTER_LINEAR);old=cv.remap(self.gray,mx,my,cv.INTER_LINEAR)
            valid=(np.linalg.norm(flow+back,axis=2)<1.25)&(np.abs(gray.astype(np.float32)-old)<18)&(mx>=1)&(my>=1)&(mx<gray.shape[1]-2)&(my<gray.shape[0]-2)
            full=cv.resize(flow,(w,h));full[:,:,0]*=w/size[0];full[:,:,1]*=h/size[1]
            y,x=np.indices((h,w),dtype=np.float32);prior=cv.remap(self.alpha,x+full[:,:,0],y+full[:,:,1],cv.INTER_LINEAR)
            # Restrict history to the current uncertain edge, with bounded disagreement.
            weight=.38*cv.resize(valid.astype(np.float32),(w,h))*np.clip(1-np.abs(a-prior)/.45,0,1)*((a>.05)&(a<.95))
        result=a*(1-weight)+prior*weight
        self.gray=gray;self.alpha=result.copy()
        return result,{'history_fraction':float(np.mean(weight>0)),'mean_change':float(np.mean(np.abs(result-a)))}


def relative_occlusion(depth,anchor,margin=.07):
    """Explicit plane anchor on normalized inverse depth; fail on ambiguous support."""
    d=np.asarray(depth,dtype=np.float32)
    if d.ndim!=2 or min(d.shape)<8 or not np.isfinite(d).all() or d.min()<0 or d.max()>1 or np.ptp(d)<.12:raise ValueError('Unusable relative depth')
    if not .02<=margin<=.2 or len(anchor)!=2 or not all(math.isfinite(v) and 0<=v<=1 for v in anchor):raise ValueError('Invalid depth anchor')
    h,w=d.shape;x=round(anchor[0]*(w-1));y=round(anchor[1]*(h-1));r=max(2,round(min(h,w)*.025))
    patch=d[max(0,y-r):y+r+1,max(0,x-r):x+r+1];lo,mid,hi=np.percentile(patch,[10,50,90])
    if hi-lo>.10:raise ValueError('Ambiguous plane depth')
    a=np.clip((d-mid-margin)/.07,0,1);a=a*a*(3-2*a)
    return a.astype(np.float32),float(mid)


def place_layer(background,asset,quad,*,foreground=None,shadow=0.,reflection=0.,light=0.,opacity=1.):
    """Project premultiplied BGRA onto a convex quad; optional 2D ground effects.
    Quad order TL,TR,BR,BL. Reflection assumes horizontal screen-space ground.
    """
    _image(background);h,w=background.shape[:2]
    if asset.ndim!=3 or asset.shape[2]!=4 or asset.dtype!=np.uint8 or min(asset.shape[:2])<2 or max(asset.shape[:2])>4096:raise ValueError('Invalid asset')
    q=np.asarray(quad,np.float32)
    if q.shape!=(4,2) or not np.isfinite(q).all() or not cv.isContourConvex(q) or cv.contourArea(q)<4 or np.max(np.abs(q))>2*max(w,h):raise ValueError('Invalid layer quad')
    if not 0<=shadow<=.6 or not 0<=reflection<=.4:raise ValueError('Invalid ground effect')
    if not 0<=light<=1 or not 0<=opacity<=1:raise ValueError('Invalid projection appearance')
    occ=None if foreground is None else _matte(foreground,(h,w))
    ah,aw=asset.shape[:2];rgba=asset.astype(np.float32)/255;rgba[:,:,:3]*=rgba[:,:,3:4]
    m=cv.getPerspectiveTransform(np.float32([[0,0],[aw-1,0],[aw-1,ah-1],[0,ah-1]]),q)
    layer=cv.warpPerspective(rgba,m,(w,h))*opacity;a=layer[:,:,3:4];base=background.astype(np.float32)/255;out=base.copy()
    if light:
        luma=cv.cvtColor(base,cv.COLOR_BGR2GRAY)
        local=cv.GaussianBlur(luma,(0,0),max(1.,min(h,w)*.018))
        gain=1-light*(1-np.clip(.35+local,.35,1.))
        layer[:,:,:3]*=gain[:,:,None]
    ground=float((q[2,1]+q[3,1])/2)
    if shadow:
        # Compress the existing silhouette towards the specified ground plane.
        s=cv.warpAffine(a[:,:,0],np.float32([[1,-.28,.28*ground],[0,.24,.76*ground]]),(w,h))
        s=cv.GaussianBlur(s,(0,0),max(1.,min(h,w)*.012))*shadow;out*=1-s[:,:,None]
    if reflection:
        ref=cv.warpAffine(layer,np.float32([[1,0,0],[0,-.55,1.55*ground]]),(w,h))
        fade=np.clip(1-(np.arange(h,dtype=np.float32)-ground)/max(1.,h*.22),0,1)*(np.arange(h)>=ground)
        ref*=fade[:,None,None]*reflection;out=ref[:,:,:3]+out*(1-ref[:,:,3:4])
    out=layer[:,:,:3]+out*(1-a)
    if occ is not None:out=out*(1-occ[:,:,None])+base*occ[:,:,None]
    return np.rint(np.clip(out,0,1)*255).astype(np.uint8)


class CharacterMemory:
    """User-enrolled fictional character/prop templates; reject ambiguous matches.
    Local ORB geometry is evidence of shared visual detail, not semantic recognition.
    """
    def __init__(self):
        self.orb=cv.ORB_create(nfeatures=1200,fastThreshold=12);self.views=[]

    def _features(self,image):
        _image(image);h,w=image.shape[:2];s=min(1.,640/max(h,w));im=cv.resize(image,(max(8,round(w*s)),max(8,round(h*s))))
        gray=cv.cvtColor(im,cv.COLOR_BGR2GRAY);gray=cv.createCLAHE(2.,(8,8)).apply(gray)
        kp,desc=self.orb.detectAndCompute(gray,None)
        return np.float32([k.pt for k in kp]),desc

    def enroll(self,name,image):
        if not isinstance(name,str) or not name.strip() or len(name)>80 or len(self.views)>=32:raise ValueError('Invalid enrollment')
        points,desc=self._features(image)
        if desc is None or len(desc)<12:raise ValueError('Too few visual features')
        self.views.append((name,points,desc))

    def query(self,image):
        pts,desc=self._features(image);scores={}
        if desc is None or len(desc)<12:return None
        bf=cv.BFMatcher(cv.NORM_HAMMING)
        for name,p,d in self.views:
            pairs=bf.knnMatch(d,desc,k=2);good=[v[0] for v in pairs if len(v)==2 and v[0].distance<.72*v[1].distance]
            if len(good)<12:continue
            src=np.float32([p[m.queryIdx] for m in good]);dst=np.float32([pts[m.trainIdx] for m in good])
            _,inside=cv.estimateAffinePartial2D(src,dst,method=cv.RANSAC,ransacReprojThreshold=3.)
            if inside is None:continue
            n=int(inside.sum());ratio=n/len(good)
            if n<10 or ratio<.60:continue
            in_src=src[inside.ravel()>0];in_dst=dst[inside.ravel()>0]
            if cv.contourArea(cv.convexHull(in_src))<90 or cv.contourArea(cv.convexHull(in_dst))<90:continue
            score=n*ratio;scores[name]=max(scores.get(name,0),score)
        ranked=sorted(scores.items(),key=lambda x:(-x[1],x[0]))
        if not ranked or (len(ranked)>1 and ranked[0][1]<1.5*ranked[1][1]):return None
        return {'template':ranked[0][0],'score':round(ranked[0][1],3)}


def story_plan(total_frames,opening,ending,performance,inserts=()):
    """Explicit frame-locked bookends and nonoverlapping story inserts; no retiming.
    Rows: (destination start, length, source name, source start). No generated footage.
    """
    if type(total_frames) is not int or not 1<=total_frames<=86400:raise ValueError('Invalid frame clock')
    def check(row):
        at,n,source,start=row
        if any(type(x) is not int for x in (at,n,start)) or at<0 or n<=0 or start<0 or at+n>total_frames or not isinstance(source,str) or not source:raise ValueError('Invalid scene interval')
        return at,n,source,start
    base=check(performance)
    if base[:2]!=(0,total_frames):raise ValueError('Performance must cover song')
    rows=sorted([check(r) for r in (opening,ending,*inserts) if r is not None]);out=[];cursor=0
    if opening is not None and opening[0]!=0:raise ValueError('Opening must begin at zero')
    if ending is not None and ending[0]+ending[1]!=total_frames:raise ValueError('Ending must finish at song end')
    for at,n,source,start in rows:
        if at<cursor:raise ValueError('Overlapping story intervals')
        if at>cursor:out.append((cursor,at-cursor,base[2],base[3]+cursor))
        out.append((at,n,source,start));cursor=at+n
    if cursor<total_frames:out.append((cursor,total_frames-cursor,base[2],base[3]+cursor))
    return out


class DepthPlacement:
    """Reject invisible or jumping projections rather than fabricate occlusion."""
    def __init__(self,min_visible=.20,max_jump=.18):
        if not 0<min_visible<1 or not 0<max_jump<1:raise ValueError('Invalid visibility policy')
        self.minimum=min_visible;self.jump=max_jump;self.previous=None;self.failed=False

    def update(self,frame,depth,anchor,asset,quad,*,render=True):
        if self.failed:raise ValueError('Placement already rejected')
        try:
            _image(frame)
            if np.shape(depth)!=frame.shape[:2]:raise ValueError('Depth must match the picture')
            occ,level=relative_occlusion(depth,anchor)
            # Single-channel alpha warp retains the legacy 8-bit coverage quantization.
            if type(render) is not bool:raise ValueError('Invalid projection render setting')
            ink=projected_ink(asset,quad,(frame.shape[1],frame.shape[0]))
            if ink.sum()<16:raise ValueError('Insufficient on-screen ink')
            visible=float(np.sum(ink*(1-occ))/ink.sum())
            if visible<self.minimum or self.previous is not None and abs(visible-self.previous)>self.jump:raise ValueError('Unstable depth visibility')
            self.previous=visible
            return (place_layer(frame,asset,quad,foreground=occ) if render else None),{'visible_ink':visible,'anchor_depth':level},occ
        except ValueError:
            self.failed=True;raise


def title_asset(asset,progress):
    """Animate existing decorative lettering with a smooth reveal, preserving alpha."""
    if asset.ndim!=3 or asset.shape[2]!=4 or asset.dtype!=np.uint8 or not math.isfinite(progress) or not 0<=progress<=1:raise ValueError('Invalid title animation')
    out=asset.copy();h,w=out.shape[:2];x=np.arange(w,dtype=np.float32)/max(1,w-1)
    edge=np.clip((progress*1.2-x)/.2,0,1);edge=edge*edge*(3-2*edge)
    out[:,:,3]=np.rint(out[:,:,3]*edge[None,:]).astype(np.uint8)
    return out
