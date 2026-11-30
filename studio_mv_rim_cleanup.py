"""Conservative optional removal of strongly background-colored silhouette rims.
Never adds foreground; preserves the solid core and disconnected ambiguous pixels.
A color match cannot certify semantic hair, skin or hidden anatomy.
"""
import cv2 as cv
import numpy as np
from studio_mv_edge_matte import _nearest


def prune_background_rim(frame,alpha,*,radius=9):
    if frame.dtype!=np.uint8 or frame.ndim!=3 or frame.shape[2]!=3 or min(frame.shape[:2])<32 or max(frame.shape[:2])>1920:
        raise ValueError('Invalid rim cleanup picture')
    a=np.asarray(alpha,dtype=np.float32)
    if a.shape!=frame.shape[:2] or not np.isfinite(a).all() or a.min()<0 or a.max()>1 or type(radius) is not int or not 4<=radius<=12:
        raise ValueError('Invalid rim cleanup matte or radius')
    m=a>=.5;k=cv.getStructuringElement(cv.MORPH_ELLIPSE,(2*radius+1,2*radius+1));core=cv.erode(m.astype(np.uint8),k)>0
    bg=~(cv.dilate(m.astype(np.uint8),cv.getStructuringElement(cv.MORPH_ELLIPSE,(5,5)))>0)
    if core.sum()<32 or bg.sum()<32:return a.copy(),{'removed_fraction':0.,'trusted_pixels':0,'applied':False}
    band=m&~core;im=frame.astype(np.float32)/255.;fg=_nearest(im,core);bk=_nearest(im,bg)
    df=np.linalg.norm(im-fg,axis=2);db=np.linalg.norm(im-bk,axis=2);contrast=np.linalg.norm(fg-bk,axis=2)
    # Match actual nearby exterior color, not merely a low alpha value. High
    # contrast is required; ambiguous strands and similar-color objects stay.
    possible=band&(db<.085)&(df>.18)&(contrast>.22)&(db<df*.28)
    _,labels=cv.connectedComponents(((~m)|possible).astype(np.uint8),connectivity=8)
    connected=possible&np.isin(labels,np.unique(labels[bg]))
    strength=np.clip(1-db/.12,0,1)*np.clip((df-.14)/.16,0,1)*np.clip((contrast-.18)/.15,0,1)
    out=a.copy();out[connected]*=(1-strength[connected])
    fraction=float(np.sum(a-out)/max(1.,np.sum(a)))
    # An unexpectedly large proposed change is unsafe; do not silently erode.
    if fraction>.06:return a.copy(),{'removed_fraction':0.,'proposed_fraction':fraction,'trusted_pixels':int(connected.sum()),'applied':False}
    return out,{'removed_fraction':fraction,'trusted_pixels':int(connected.sum()),'applied':bool(np.any(connected))}
