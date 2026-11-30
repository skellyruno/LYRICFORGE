"""Optional trimap edge refinement for an already selected matte.
Local foreground/background color separation; not automatic subject detection.
"""
import cv2 as cv
import numpy as np


def _nearest(frame,core):
    _,labels=cv.distanceTransformWithLabels((~core).astype(np.uint8),cv.DIST_L2,5,labelType=cv.DIST_LABEL_PIXEL)
    table=np.zeros((int(labels.max())+1,3),np.float32);table[labels[core]]=frame[core]
    return table[labels]


def refine_edge(frame,alpha,radius=3):
    """Return BGR straight foreground and soft matte; only change the boundary band.
    High-contrast color projection is trusted; ambiguous color retains input alpha.
    Conservative matte priors prevent distant new components and preserve solid core.
    """
    if frame.ndim!=3 or frame.shape[2]!=3 or frame.dtype!=np.uint8 or max(frame.shape[:2])>1920 or min(frame.shape[:2])<16:raise ValueError('Invalid matte picture')
    a=np.asarray(alpha,np.float32)
    if a.shape!=frame.shape[:2] or not np.isfinite(a).all() or a.min()<0 or a.max()>1 or type(radius) is not int or not 1<=radius<=5:raise ValueError('Invalid edge matte')
    kernel=cv.getStructuringElement(cv.MORPH_ELLIPSE,(2*radius+1,2*radius+1))
    m=(a>=.5).astype(np.uint8);core=cv.erode(m,kernel)>0;outer=cv.dilate(m,kernel)>0;bg=~outer
    if core.sum()<16 or bg.sum()<16:raise ValueError('Insufficient matte color support')
    band=outer&~core
    # Bound nearest-color computation to the selected subject plus guard band.
    y,x=np.where(outer);h,w=a.shape;r=radius+2;sl=np.s_[max(0,y.min()-r):min(h,y.max()+r+1),max(0,x.min()-r):min(w,x.max()+r+1)]
    im=frame[sl].astype(np.float32)/255;fg=_nearest(im,core[sl]);bk=_nearest(im,bg[sl]);v=fg-bk
    denom=np.sum(v*v,axis=2);estimate=np.clip(np.sum((im-bk)*v,axis=2)/np.maximum(denom,1e-6),0,1)
    residual=np.linalg.norm(im-(bk+estimate[:,:,None]*v),axis=2)
    trust=np.clip((denom-.025)/.12,0,1)*np.clip(1-residual/.16,0,1)*band[sl]
    prior=a[sl];refined=prior*(1-trust)+estimate*trust
    # Avoid destabilizing faint isolated hairs: use nearest foreground at low alpha,
    # with bounded decontamination rather than division by tiny opacity.
    clean=np.clip((im-(1-refined[:,:,None])*bk)/np.maximum(refined[:,:,None],.08),0,1)
    clean=np.where(refined[:,:,None]<.15,fg,clean)
    weight=trust[:,:,None]*np.clip((1-refined[:,:,None])/.35,0,1)
    rgb=frame.copy();rgb[sl]=np.rint(np.clip(im*(1-weight)+clean*weight,0,1)*255).astype(np.uint8)
    out=a.copy();out[sl]=np.clip(refined,0,1)
    return rgb,out,{'edge_fraction':float(band.mean()),'trusted_fraction':float(np.count_nonzero(trust>.5)/max(1,band.sum()))}
