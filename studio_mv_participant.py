"""Asset-independent 2.5D participant placement. Explicit ground/depth anchors.
Relative depth and contact shading are approximations, not metric 3D lighting.
"""
import math
import cv2 as cv
import numpy as np
from studio_mv_ambient import AmbientField, linear_over, linear_shadow
from studio_mv_ground import receiver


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


def contact_footprints(alpha):
    """Visible lower silhouette support in rendered pixels, not anatomical feet.

    Use only near-bottom opaque spans with enough area to reject stray pixels.
    The caller must explicitly request planted-pose alignment. Raised limbs do
    not create a separate shadow lobe; no pose or light direction is inferred.
    """
    a=np.asarray(alpha,dtype=np.float32)
    if a.ndim!=2 or not np.isfinite(a).all() or a.min()<-1e-6 or a.max()>1+1e-6:raise ValueError('Invalid contact silhouette')
    h,w=a.shape;opaque=a>=.65
    rows=np.flatnonzero(opaque.sum(axis=1)>=max(2,round(w*.015)))
    if not len(rows):return []
    bottom=int(rows[-1]);band=max(2,round(h*.045));start=max(0,bottom-band+1)
    patch=opaque[start:bottom+1];supported=patch.sum(axis=0)>=min(2,len(patch))
    # A single antialiased column cannot establish a separate support point.
    spans=np.flatnonzero(np.diff(np.r_[False,supported,False].astype(np.int8)))
    result=[]
    for l,r in spans.reshape(-1,2):
        if r-l<max(2,round(w*.02)):continue
        yy,xx=np.where(patch[:,l:r]);area=len(xx)
        if area<4:continue
        result.append((float(l+xx.mean()),float(start+yy.max()),float(r-l),area))
    # Bounded lobe count; retain the largest support regions deterministically.
    return sorted(sorted(result,key=lambda v:(-v[3],v[0]))[:4],key=lambda v:v[0])


def footprint_shadow(gy,gx,base,footprints,left,top,th,tw):
    """Local contact lobes plus weaker broad ambient shade, bounded to [0,1]."""
    shade=base*.28
    for cx,cy,width,_ in footprints:
        sx=max(1.5,min(width*.65,tw*.20));sy=max(1.5,th*.018)
        lobe=np.exp(-.5*(((gx-left-cx)/sx)**2+((gy-top-cy)/sy)**2)).astype(np.float32)
        shade=np.maximum(shade,lobe)
    return shade


class Participant:
    """Short shot, caller supplies fresh relative inverse depth and a BGRA view.
    Ground point means bottom of the silhouette or explicit stable registration.
    An independent depth anchor is needed when the contact point is obstructed.
    Fail closed on cuts, ambiguous planes, clipping or abrupt visibility loss.
    """
    def __init__(self):
        self.gray=None;self.gain=None;self.visibility=None;self.failed=False;self.geometry=None;self.exposure_mode=None;self.ambient=AmbientField();self.ambient_mode=None;self.ground_mode=None

    def render(self,frame,depth,asset,placement,anchor,*,shadow=.25,light=.6,opacity=1.,registration=None,contact_lock=False,exposure_match=False,ambient_relight=False,ground_contact=False):
        if self.failed:raise ValueError('Participant shot already rejected')
        try:return self._render(frame,depth,asset,placement,anchor,shadow,light,opacity,registration,contact_lock,exposure_match,ambient_relight,ground_contact)
        except ValueError:self.failed=True;raise

    def _render(self,frame,depth,asset,placement,anchor,shadow,light,opacity,registration,contact_lock,exposure_match,ambient_relight,ground_contact):
        if type(ground_contact) is not bool or (ground_contact and not shadow>0) or (self.ground_mode is not None and self.ground_mode!=ground_contact):raise ValueError('Invalid or changed ground contact mode')
        if type(ambient_relight) is not bool or (ambient_relight and not exposure_match) or (self.ambient_mode is not None and self.ambient_mode!=ambient_relight):raise ValueError('Invalid or changed ambient relighting mode')
        if type(exposure_match) is not bool or (self.exposure_mode is not None and self.exposure_mode!=exposure_match):raise ValueError('Invalid or changed exposure match mode')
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
        if type(contact_lock) is not bool or (contact_lock and registration is None):raise ValueError('Contact lock requires stable animated registration')
        source_crop=asset[t:b,l:r];crop=source_crop.astype(np.float32)/255
        ch,cw=crop.shape[:2];th=round(h*height);tw=max(1,round(th*cw/ch));left=round(x*w-tw/2);bottom=round(y*h);top=bottom-th
        # Align a supported lower silhouette (not an isolated faint hair/noise pixel).
        # Keep the union registration scale. Explicit opt-in only for planted poses.
        offset=0;contact_bottom=bottom
        if contact_lock:
            support=np.count_nonzero(crop[:,:,3]>=.65,axis=1)
            rows=np.flatnonzero(support>=max(2,round(cw*.015)))
            if not len(rows):raise ValueError('Contact lock has no supported silhouette')
            offset=round((ch-1-int(rows[-1]))*th/ch)
            if offset>th*.25:raise ValueError('Contact lock displacement exceeds a quarter of character height')
            top+=offset;bottom+=offset
            # The registration's transparent lower padding can extend past canvas,
            # but do not crop a live participant at this stage.
        if left<0 or top<0 or left+tw>w or bottom>h:raise ValueError('Participant placement would clip')
        px,py=round(ax*(w-1)),round(ay*(h-1));r=max(2,round(min(h,w)*.018))
        patch=d[max(0,py-r):py+r+1,max(0,px-r):px+r+1];lo,level,hi=np.percentile(patch,[10,50,90])
        if hi-lo>.10:raise ValueError('Ambiguous participant anchor')
        crop[:,:,:3]*=crop[:,:,3:4];layer=cv.resize(crop,(tw,th),interpolation=cv.INTER_AREA if th<ch else cv.INTER_LINEAR)
        sl=np.s_[top:bottom,left:left+tw];a=layer[:,:,3];ink=float(a.sum())
        occ=np.clip((d[sl]-level-.055)/.065,0,1);occ=occ*occ*(3-2*occ)
        visible=float(np.sum(a*(1-occ))/max(ink,1e-6))
        if ink<16 or visible<.18 or self.visibility is not None and abs(visible-self.visibility)>.20:raise ValueError('Unstable participant visibility')
        # Estimate environment color only from pixels near the anchor depth.
        rr=max(r,round(min(h,w)*.07));s=np.s_[max(0,py-rr):py+rr+1,max(0,px-rr):px+rr+1];valid=np.abs(d[s]-level)<.085
        if valid.sum()<32:raise ValueError('Insufficient participant lighting support')
        color=np.median(frame[s][valid].astype(np.float32)/255,axis=0);lum=float(np.mean(color));chroma=color/max(lum,.06)
        ambient_metrics=None
        if exposure_match:
            # Scene-referred attenuation heuristic in linear-light RGB, not a
            # recovered illuminant. Use solid source alpha and local depth support.
            def linear(v):return np.where(v<=.04045,v/12.92,((v+.055)/1.055)**2.4)
            weights=np.array([.0722,.7152,.2126],np.float32)
            solid=source_crop;opaque=solid[:,:,3]>=166
            if np.count_nonzero(opaque)<16:raise ValueError('Insufficient exposure artwork support')
            source_luma=float(np.percentile(linear(solid[:,:,:3][opaque].astype(np.float32)/255)@weights,90))
            env_luma=float(np.percentile(linear(frame[s][valid].astype(np.float32)/255)@weights,90))
            ratio=np.clip(1.5*env_luma/max(source_luma,.001),.015,1.)
            env=linear(color);tint=np.clip(env/max(float(env@weights),.001),.8,1.2)
            target=np.clip(ratio*tint,.015,1.)
            gain=target if self.gain is None else .8*self.gain+.2*target
            if light:
                straight=np.divide(layer[:,:,:3],layer[:,:,3:4],out=np.zeros_like(layer[:,:,:3]),where=layer[:,:,3:4]>1e-6)
                spatial=1.
                if ambient_relight:spatial,ambient_metrics=self.ambient.update(frame,d,float(level),(left,top,left+tw,bottom),color)
                rgb=linear(np.clip(straight,0,1))*(1-light+light*(np.minimum(gain*spatial,1.) if ambient_relight else gain))
                srgb=np.where(rgb<=.0031308,12.92*rgb,1.055*np.power(rgb,1/2.4)-.055)
                layer[:,:,:3]=np.clip(srgb,0,1)*layer[:,:,3:4]
            layer[:,:,:3]*=opacity;layer[:,:,3]*=opacity
        else:
            target=np.clip((.55+lum*.75)*np.clip(chroma,.78,1.22),.45,1.25);gain=target if self.gain is None else .8*self.gain+.2*target
            layer[:,:,:3]=np.minimum(layer[:,:,:3]*(1-light+light*gain),layer[:,:,3:4])*opacity;layer[:,:,3]*=opacity
        # Work only inside the union of the subject and the bounded contact shadow.
        # A seven-sigma Gaussian tail is below 2.3e-11 (far below 8-bit precision).
        sx,sy=max(2,tw*.29),max(2,th*.035)
        l0,t0,r0,b0=left,top,left+tw,bottom
        if shadow:
            l0=min(l0,max(0,math.floor(x*w-7*sx)));r0=max(r0,min(w,math.ceil(x*w+7*sx)+1))
            t0=min(t0,max(0,math.floor(contact_bottom-7*sy)));b0=max(b0,min(h,math.ceil(contact_bottom+7*sy)+1))
        roi=np.s_[t0:b0,l0:r0];out=frame[roi].astype(np.float32)/255
        support=0.;footprints=[];ground_metrics=None
        if contact_lock or ground_contact:footprints=contact_footprints(a)
        if shadow:
            gy,gx=np.ogrid[t0:b0,l0:r0];dist=((gx-x*w)/sx)**2+((gy-contact_bottom)/sy)**2
            local=d[roi];near=np.clip((local-level-.055)/.065,0,1);near=near*near*(3-2*near)
            ground=np.clip(1-np.abs(local-level)/.09,0,1)*(1-near)
            if ground_contact:
                connected,ground_metrics=receiver(local,float(level),footprints,(left-l0,top-t0),(th,tw))
                ground*=connected
            falloff=np.exp(-.5*dist).astype(np.float32)
            if contact_lock and footprints:falloff=footprint_shadow(gy,gx,falloff,footprints,left,top,th,tw)
            support=float(np.sum(falloff*ground)/max(1e-6,falloff.sum()))
            transmission=1-(falloff*ground*shadow*opacity)[:,:,None]
            if ambient_relight:out=linear_shadow(out,transmission)
            else:out*=transmission
        v=(1-occ)[:,:,None];alpha=layer[:,:,3:4]*v
        local_sl=np.s_[top-t0:bottom-t0,left-l0:left-l0+tw]
        if ambient_relight:out[local_sl]=linear_over(out[local_sl],layer[:,:,:3]*v,alpha)
        else:out[local_sl]=layer[:,:,:3]*v+out[local_sl]*(1-alpha)
        result=frame.copy();result[roi]=np.rint(np.clip(out,0,1)*255).astype(np.uint8)
        self.gray=gray;self.gain=gain;self.visibility=visible;self.geometry=geometry;self.exposure_mode=exposure_match;self.ambient_mode=ambient_relight;self.ground_mode=ground_contact
        return result,{'visible':visible,'depth':float(level),'light_gain':gain.tolist(),'contact_support':support,'contact_offset_px':offset,'contact_footprints':len(footprints),**({'ambient_field':ambient_metrics or dict(supported_fraction=0.,gain_min=1.,gain_max=1.)} if ambient_relight else {}),**({'ground_contact':ground_metrics} if ground_contact else {})}
