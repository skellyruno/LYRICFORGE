"""Experimental planar appearance matching, not a semantic/depth matte.
Reference-plane photometry is robust to global brightness changes. New content
that is inconsistent with the aligned plane attenuates the graphic; uncertain
pixels are treated conservatively rather than painted over.
"""
import cv2
import numpy as np

def composite(reference,current,canvas,transform):
    H,W=current.shape[:2]
    # Warp premultiplied colour, then unpremultiply to avoid dark fringe.
    source=canvas.astype(np.float32)/255.
    source[:,:,:3]*=source[:,:,3:4]
    warped=cv2.warpPerspective(source,transform,(W,H))
    alpha=warped[:,:,3]
    active=alpha>.005
    if not active.any():return np.zeros_like(canvas),0
    # Estimate photometric change across the tracked surface, including
    # the non-ink pixels. Bound the region with the warped reference ROI.
    ref=cv2.warpPerspective(reference,transform,(W,H))
    support=cv2.warpPerspective(np.full(reference.shape[:2],255,np.uint8),transform,(W,H))>250
    yy,xx=np.where(active);x0,x1=max(0,int(xx.min())-8),min(W,int(xx.max())+9);y0,y1=max(0,int(yy.min())-8),min(H,int(yy.max())+9)
    sl=np.s_[y0:y1,x0:x1]
    base=cv2.cvtColor(ref[sl],cv2.COLOR_BGR2GRAY).astype(np.float32)
    now=cv2.cvtColor(current[sl],cv2.COLOR_BGR2GRAY).astype(np.float32)
    valid=support[sl]
    if valid.sum()<64:return np.zeros_like(canvas),0
    # Median gain/offset fit on samples with similar local texture; use
    # quantiles to avoid chasing isolated foreground intrusions.
    sample=valid & (base>12)&(base<240)
    if sample.sum()<64:sample=valid
    x=base[sample];y=now[sample]
    qx=np.percentile(x,[25,75]);qy=np.percentile(y,[25,75])
    gain=float(np.clip((qy[1]-qy[0])/max(12.,qx[1]-qx[0]),.55,1.65))
    offset=float(np.clip(np.median(y-gain*x),-70,70))
    error=np.abs(now-(gain*base+offset))
    median=float(np.median(error[valid]));mad=float(np.median(np.abs(error[valid]-median)))
    threshold=float(np.clip(median+3.5*mad+8,18,42))
    # Reject broad disagreement. A plane that cannot be matched should
    # not suddenly receive a fully visible decal.
    if median>42:return np.zeros_like(canvas),int(active.sum())
    # Colour residual also catches similarly lit foreground with different hue.
    ref_color=ref[sl].astype(np.float32);cur_color=current[sl].astype(np.float32)
    expected=np.clip(gain*ref_color+offset,0,255)
    residual=np.maximum(error,np.mean(np.abs(cur_color-expected),axis=2))
    foreground=(residual>threshold).astype(np.uint8)
    kernel=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(3,3))
    foreground=cv2.morphologyEx(foreground,cv2.MORPH_OPEN,kernel)
    foreground=cv2.morphologyEx(foreground,cv2.MORPH_CLOSE,kernel)
    foreground=cv2.dilate(foreground,kernel)
    matte=cv2.GaussianBlur(foreground.astype(np.float32),(5,5),0)
    visible=np.clip(1-matte,0,1)*valid
    out=np.zeros_like(canvas)
    a=alpha[sl];rgb=warped[sl][:,:,:3]/np.maximum(a[:,:,None],1e-6)
    # Modulate ink by actual local illumination rather than using a flat
    # overlay; retain colour and some texture from the surface.
    light=np.clip((cv2.GaussianBlur(now,(7,7),0)+48)/175,.30,1.30)
    rgb=np.clip(rgb*light[:,:,None],0,1)
    out[sl][:,:,:3]=np.rint(rgb*255).astype(np.uint8)
    out[sl][:,:,3]=np.rint(a*visible*255).astype(np.uint8)
    return out,int(np.count_nonzero((a>.005)&(visible<.5)))
