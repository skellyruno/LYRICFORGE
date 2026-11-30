"""Asset-independent 2.5D participant placement. Explicit ground/depth anchors.
Relative depth and contact shading are approximations, not metric 3D lighting.
"""
import math
import cv2 as cv
import numpy as np


def motion_at(keys, frame):
    """Interpolate explicit (frame,x,y,height) keys on the original frame clock."""
    if not isinstance(keys,(tuple,list)) or not 1<=len(keys)<=64 or type(frame) is not int:
        raise ValueError('Invalid participant keyframes')
    prev=-1
    for k,x,y,h in keys:
        if type(k) is not int or k<=prev or not all(map(math.isfinite,(x,y,h))) or not (0<x<1 and 0<y<1 and .05<=h<=.85):
            raise ValueError('Invalid participant keyframe')
        prev=k
    if not keys[0][0]<=frame<=keys[-1][0]:raise ValueError('Participant motion outside keyframes')
    for a,b in zip(keys,keys[1:]):
        if frame<=b[0]:
            u=(frame-a[0])/(b[0]-a[0]);u=u*u*(3-2*u)
            return tuple((1-u)*p+u*q for p,q in zip(a[1:],b[1:]))
    return tuple(keys[-1][1:])


class Participant:
    """Short shot, caller supplies fresh relative inverse depth and a BGRA view.
    Ground point means bottom of the silhouette or explicit stable registration.
    An independent depth anchor is needed when the contact point is obstructed.
    Fail closed on cuts, ambiguous planes, clipping or abrupt visibility loss.
    """
    def __init__(self):
        self.gray=None;self.gain=None;self.visibility=None;self.failed=False;self.geometry=None

    def render(self,frame,depth,asset,placement,anchor,*,shadow=.25,light=.6,opacity=1.,registration=None):
        if self.failed:raise ValueError('Participant shot already rejected')
        try:return self._render(frame,depth,asset,placement,anchor,shadow,light,opacity,registration)
        except ValueError:self.failed=True;raise

    def _render(self,frame,depth,asset,placement,anchor,shadow,light,opacity,registration):
        if frame.dtype!=np.uint8 or frame.ndim!=3 or frame.shape[2]!=3 or not 32<=min(frame.shape[:2]) or max(frame.shape[:2])>1920:
            raise ValueError('Invalid participant picture')
        h,w=frame.shape[:2];d=np.asarray(depth,dtype=np.float32)
        if d.shape!=(h,w) or not np.isfinite(d).all() or d.min()<0 or d.max()>1 or np.ptp(d)<.12:
            raise ValueError('Unusable participant depth')
        if asset.dtype!=np.uint8 or asset.ndim!=3 or asset.shape[2]!=4 or not 2<=min(asset.shape[:2]) or max(asset.shape[:2])>4096:
            raise ValueError('Invalid participant artwork')
        x,y,height=placement;ax,ay=anchor
        if not all(map(math.isfinite,(x,y,height,ax,ay,shadow,light,opacity))) or not (0<x<1 and 0<y<1 and .05<=height<=.85 and 0<=ax<=1 and 0<=ay<=1 and 0<=shadow<=.6 and 0<=light<=1 and 0<=opacity<=1):
            raise ValueError('Invalid participant placement')
        gray=cv.resize(cv.cvtColor(frame,cv.COLOR_BGR2GRAY),(96,54),interpolation=cv.INTER_AREA)
        if self.gray is not None and np.mean(cv.absdiff(gray,self.gray))/255>.18:raise ValueError('Participant shot cut')
        yy,xx=np.where(asset[:,:,3]>4)
        if len(xx)<16:raise ValueError('Empty participant silhouette')
        if registration is None:
            l,t,r,b=int(xx.min()),int(yy.min()),int(xx.max())+1,int(yy.max())+1
        else:
            if len(registration)!=4 or any(type(v) is not int for v in registration):raise ValueError('Invalid sprite registration')
            l,t,r,b=registration
            if not (0<=l<=xx.min()<=xx.max()<r<=asset.shape[1] and 0<=t<=yy.min()<=yy.max()<b<=asset.shape[0]):raise ValueError('Sprite outside registration')
        geometry=(frame.shape,asset.shape,tuple(registration) if registration is not None else None)
        if self.geometry is not None and geometry!=self.geometry:raise ValueError('Participant registration changed')
        crop=asset[t:b,l:r].astype(np.float32)/255
        ch,cw=crop.shape[:2];th=round(h*height);tw=max(1,round(th*cw/ch));left=round(x*w-tw/2);bottom=round(y*h);top=bottom-th
        if left<0 or top<0 or left+tw>w or bottom>h:raise ValueError('Participant placement would clip')
        px,py=round(ax*(w-1)),round(ay*(h-1));r=max(2,round(min(h,w)*.018))
        patch=d[max(0,py-r):py+r+1,max(0,px-r):px+r+1];lo,level,hi=np.percentile(patch,[10,50,90])
        if hi-lo>.10:raise ValueError('Ambiguous participant anchor')
        occ=np.clip((d-level-.055)/.065,0,1);occ=occ*occ*(3-2*occ)
        crop[:,:,:3]*=crop[:,:,3:4];layer=cv.resize(crop,(tw,th),interpolation=cv.INTER_AREA if th<ch else cv.INTER_LINEAR)
        sl=np.s_[top:bottom,left:left+tw];a=layer[:,:,3];ink=float(a.sum());visible=float(np.sum(a*(1-occ[sl]))/max(ink,1e-6))
        if ink<16 or visible<.18 or self.visibility is not None and abs(visible-self.visibility)>.20:raise ValueError('Unstable participant visibility')
        # Estimate environment color only from pixels near the anchor depth.
        rr=max(r,round(min(h,w)*.07));s=np.s_[max(0,py-rr):py+rr+1,max(0,px-rr):px+rr+1];valid=np.abs(d[s]-level)<.085
        if valid.sum()<32:raise ValueError('Insufficient participant lighting support')
        color=np.median(frame[s][valid].astype(np.float32)/255,axis=0);lum=float(np.mean(color));chroma=color/max(lum,.06)
        target=np.clip((.55+lum*.75)*np.clip(chroma,.78,1.22),.45,1.25);gain=target if self.gain is None else .8*self.gain+.2*target
        layer[:,:,:3]=np.minimum(layer[:,:,:3]*(1-light+light*gain),layer[:,:,3:4])*opacity;layer[:,:,3]*=opacity
        base=frame.astype(np.float32)/255;out=base.copy()
        # Contact shading only near explicit contact point, on depth-compatible ground.
        # No cast shadow on nearer people or distant scenery; never infer ground material.
        support=0.
        if shadow:
            gy,gx=np.ogrid[:h,:w];dist=((gx-x*w)/max(2,tw*.29))**2+((gy-bottom)/max(2,th*.035))**2
            ground=np.clip(1-np.abs(d-level)/.09,0,1)*(1-occ)
            falloff=np.exp(-.5*dist).astype(np.float32)
            support=float(np.sum(falloff*ground)/max(1e-6,falloff.sum()))
            contact=falloff*ground*shadow*opacity
            out*=1-contact[:,:,None]
        v=(1-occ[sl])[:,:,None];alpha=layer[:,:,3:4]*v
        out[sl]=layer[:,:,:3]*v+out[sl]*(1-alpha)
        self.gray=gray;self.gain=gain;self.visibility=visible;self.geometry=geometry
        return np.rint(np.clip(out,0,1)*255).astype(np.uint8),{'visible':visible,'depth':float(level),'light_gain':gain.tolist(),'contact_support':support}
