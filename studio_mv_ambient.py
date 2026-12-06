"""Depth-gated ambient color adaptation and linear-light compositing.
A local image-based approximation, not recovered scene illumination or 3D geometry.
"""
import cv2 as cv
import numpy as np


def linear(x):
    x=np.clip(np.asarray(x,np.float32),0,1)
    return np.where(x<=.04045,x/12.92,((x+.055)/1.055)**2.4)


def srgb(x):
    x=np.clip(np.asarray(x,np.float32),0,1)
    return np.where(x<=.0031308,12.92*x,1.055*x**(1/2.4)-.055)


_LINEAR_LUT=linear(np.arange(256,dtype=np.float32)/255)


class AmbientField:
    """Coarse, bounded field sampled only from the selected depth neighborhood."""
    def __init__(self):
        self.previous=None;self.rect=None;self.level=None

    def update(self,frame,depth,level,rect,reference):
        h,w=frame.shape[:2];l,t,r,b=rect;ref=np.asarray(reference,np.float32)
        if frame.dtype!=np.uint8 or frame.ndim!=3 or frame.shape[2]!=3 or depth.shape!=(h,w) or not np.isfinite(level) or not 0<=level<=1 or not (0<=l<r<=w and 0<=t<b<=h) or ref.shape!=(3,) or not np.isfinite(ref).all() or ref.min()<0 or ref.max()>1:
            raise ValueError('Invalid ambient field input')
        # A small padded context avoids treating the sprite rectangle as a hard sampling edge.
        pad=max(4,round(min(r-l,b-t)*.18));x0=max(0,l-pad);y0=max(0,t-pad);x1=min(w,r+pad);y1=min(h,b+pad)
        d=depth[y0:y1,x0:x1];rgb=frame[y0:y1,x0:x1]
        if not np.isfinite(d).all() or d.min()<0 or d.max()>1:raise ValueError('Invalid ambient depth')
        # Exclude foreground objects, extreme blacks, and nearly clipped colors.
        lum=cv.cvtColor(rgb,cv.COLOR_BGR2GRAY)
        weight=np.clip(1-np.abs(d-level)/.085,0,1)*np.clip((lum.astype(np.float32)-12)/16,0,1)*(lum<248)
        size=(max(4,min(32,x1-x0)),max(4,min(32,y1-y0)))
        # Resize in linear light; normalize weighted sums after smoothing, not before.
        weighted=_LINEAR_LUT[rgb]*weight[...,None]
        def coarse(v):return cv.GaussianBlur(cv.resize(v,size,interpolation=cv.INTER_AREA),(0,0),1.25)
        den=coarse(weight);num=coarse(weighted)
        sample=num/np.maximum(den[...,None],1e-6)
        weights=np.array([.0722,.7152,.2126],np.float32)
        anchor=linear(ref);anchor_y=float(anchor@weights)
        local_y=sample@weights
        confidence=np.clip((den-.20)/.40,0,1)*np.clip((anchor_y-.006)/.018,0,1)
        # Bound changes to ambient modulation: no local amplification of dark sensor noise.
        intensity=np.clip(local_y/max(anchor_y,.008),.60,1.45)
        local_tint=sample/np.maximum(local_y[...,None],.008)
        anchor_tint=anchor/max(anchor_y,.008)
        tint=np.clip(local_tint/np.maximum(anchor_tint,.10),.82,1.18)
        correction=1+(intensity[...,None]*tint-1)*confidence[...,None]
        # Crop the padded field back to the actual subject, on a fixed 16x16 grid.
        mx=np.linspace((l-x0+.5)*size[0]/(x1-x0)-.5,(r-x0-.5)*size[0]/(x1-x0)-.5,16,dtype=np.float32)
        my=np.linspace((t-y0+.5)*size[1]/(y1-y0)-.5,(b-y0-.5)*size[1]/(y1-y0)-.5,16,dtype=np.float32)
        xx,yy=np.meshgrid(mx,my)
        grid=cv.remap(correction.astype(np.float32),xx,yy,cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
        support=cv.remap(confidence.astype(np.float32),xx,yy,cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
        # Use prior only for nearby placements with fresh supporting evidence.
        if self.previous is not None and abs(level-self.level)<.05:
            pl,pt,pr,pb=self.rect
            if max(abs(l-pl),abs(r-pr))<.15*(r-l) and max(abs(t-pt),abs(b-pb))<.15*(b-t):
                delta=np.abs(grid-self.previous).max(axis=2)
                history=.65*support*np.clip(1-delta/.35,0,1)
                grid=grid*(1-history[...,None])+self.previous*history[...,None]
        # If evidence vanishes, use uniform exposure now, never stale illumination.
        grid[support<=0]=1
        self.previous=grid.copy();self.rect=tuple(rect);self.level=float(level)
        gain=cv.resize(grid,(r-l,b-t),interpolation=cv.INTER_LINEAR)
        return gain,dict(supported_fraction=float(np.mean(support>.5)),gain_min=float(gain.min()),gain_max=float(gain.max()))


def linear_over(base,premultiplied,alpha):
    """Blend only mixed-alpha pixels in linear light; preserve transparent cores."""
    a=np.clip(alpha[...,0],0,1);out=base.copy()
    opaque=a>=1.;out[opaque]=np.clip(premultiplied[opaque],0,1)
    mixed=(a>1e-7)&~opaque
    if mixed.any():
        q=a[mixed,None];straight=premultiplied[mixed]/q
        out[mixed]=srgb(linear(straight)*q+linear(base[mixed])*(1-q))
    return out


def linear_shadow(base,transmission):
    """Linear-light transmission; skip tails below 0.013 eight-bit code values."""
    q=np.clip(transmission[...,0].astype(np.float32),0,1);active=q<.9999
    out=base.copy()
    if active.any():out[active]=srgb(linear(base[active])*q[active,None])
    return out
