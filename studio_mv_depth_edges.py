"""Bounded image-guided upsampling of relative inverse depth.
Does not infer new geometry; only adjusts ambiguous interpolated depth edges.
"""
import cv2 as cv
import numpy as np


def upsample_depth(depth, frame, *, strength=.8, return_report=False):
    d=np.asarray(depth,np.float32)
    if d.ndim!=2 or min(d.shape)<2 or not np.isfinite(d).all() or d.min()<0 or d.max()>1:
        raise ValueError('Expected normalized relative depth')
    if frame.ndim!=3 or frame.shape[2]!=3 or frame.dtype!=np.uint8 or min(frame.shape[:2])<2 or max(frame.shape[:2])>4096:
        raise ValueError('Expected bounded BGR picture')
    if type(strength) not in (int,float) or not 0<=strength<=1:raise ValueError('Invalid edge refinement strength')
    h,w=frame.shape[:2];dh,dw=d.shape
    if dh>h or dw>w:raise ValueError('Depth grid must not exceed picture')
    base=cv.resize(d,(w,h),interpolation=cv.INTER_LINEAR)
    if strength==0 or (dh,dw)==(h,w):
        return (base,{'refined_fraction':0.,'max_adjustment':0.}) if return_report else base
    # Only process pixels near an existing low-resolution depth discontinuity.
    kernel=np.ones((3,3),np.uint8)
    contrast=cv.dilate(d,kernel)-cv.erode(d,kernel)
    band=cv.resize(contrast,(w,h),interpolation=cv.INTER_LINEAR)>.045
    # RGB values below this level have very poor sensor signal in dark footage.
    # No color-based sharpening at these pixels or where depth is already flat.
    lum=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
    band &= lum>=20
    y,x=np.where(band)
    result=base.copy();changed=0;peak=0.
    if len(x):
        guide=cv.resize(frame,(dw,dh),interpolation=cv.INTER_AREA).astype(np.float32)
        # Process sparse candidate pixels in bounded batches; no full-HD multi-channel float maps.
        for start in range(0,len(x),65536):
            yy,xx=y[start:start+65536],x[start:start+65536]
            sx=(xx.astype(np.float32)+.5)*(dw/w)-.5;sy=(yy.astype(np.float32)+.5)*(dh/h)-.5
            ix=np.floor(sx).astype(np.int32);iy=np.floor(sy).astype(np.int32)
            fx=sx-ix;fy=sy-iy;target=frame[yy,xx].astype(np.float32)
            values=[];colors=[];spatial=[]
            for dx,dy in ((0,0),(1,0),(0,1),(1,1)):
                gx=np.clip(ix+dx,0,dw-1);gy=np.clip(iy+dy,0,dh-1)
                values.append(d[gy,gx]);colors.append(guide[gy,gx]);spatial.append((fx if dx else 1-fx)*(fy if dy else 1-fy))
            z=np.stack(values,1);c=np.stack(colors,1);s=np.stack(spatial,1)
            spread=z.max(1)-z.min(1)
            rgbspread=np.max(c,axis=1)-np.min(c,axis=1)
            # Do not sharpen a depth edge without corresponding color separation.
            confidence=np.clip((np.mean(rgbspread,1)-12)/32,0,1)*np.clip((spread-.025)/.10,0,1)
            distance=np.mean((c-target[:,None,:])**2,axis=2)
            weight=s*np.exp(-distance/(2*22.**2));total=weight.sum(1)
            guided=(weight*z).sum(1)/np.maximum(total,1e-8)
            # If no coarse neighbor resembles the native pixel, trust bilinear depth.
            confidence*=np.clip((total-.08)/.25,0,1)
            delta=np.clip(guided-base[yy,xx],-.12,.12)*confidence*strength
            result[yy,xx]=np.clip(base[yy,xx]+delta,0,1)
            changed+=int(np.count_nonzero(np.abs(delta)>.002));peak=max(peak,float(np.max(np.abs(delta))))
    report={'refined_fraction':changed/(h*w),'max_adjustment':peak}
    return (result,report) if return_report else result
