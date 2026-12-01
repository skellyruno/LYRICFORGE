"""Torso-anchored connected-component selection for a fresh per-pose mask.
No all-person fallback, inferred hidden anatomy, or identity inference.
"""
import cv2 as cv
import numpy as np


def select_component(mask, points, valid):
    if mask is None or np.ndim(mask)!=2 or min(mask.shape)<8 or max(mask.shape)>4096:return None
    p=np.asarray(points);v=np.asarray(valid)
    if p.ndim!=2 or p.shape[0]<25 or p.shape[1]<2 or v.ndim!=1 or len(v)!=len(p) or not np.isfinite(p[:,:2]).all():return None
    h,w=mask.shape;anchors=[i for i in (11,12,23,24) if v[i] and 0<=p[i,0]<w and 0<=p[i,1]<h]
    if len(anchors)<3:return None
    binary=(mask>127).astype(np.uint8)
    if not .003<=binary.mean()<=.85:return None
    center=p[anchors,:2].mean(0)
    radius=max(2,round(min(h,w)*.025))
    # Sample the interior of the observed torso, not the outermost joints.
    seeds=np.vstack((center,.65*center+.35*p[anchors,:2]))
    count,labels,stats,_=cv.connectedComponentsWithStats(binary,connectivity=8)
    votes=np.zeros(count,np.int32);supported=0
    for sx,sy in seeds:
        x,y=np.rint([sx,sy]).astype(int)
        patch=labels[max(0,y-radius):min(h,y+radius+1),max(0,x-radius):min(w,x+radius+1)]
        if not patch.size:continue
        ids=np.bincount(patch.ravel(),minlength=count);ids[0]=0
        k=int(ids.argmax())
        if k and ids[k]>=.25*patch.size:votes[k]+=1;supported+=1
    if supported<3:return None
    k=int(votes.argmax());other=votes.copy();other[k]=0
    if votes[k]<3 or votes[k]<=other.max()+1:return None
    chosen=labels==k
    if chosen.mean()<.003 or stats[k,cv.CC_STAT_AREA]<.35*binary.sum():return None
    # Do not attempt to guess ownership of disconnected limbs or nearby people.
    return chosen.astype(np.uint8)*255


def corroborate(alpha, probability, minimum=.55):
    """Require independent person support; never add pixels to the selected mask."""
    a=np.asarray(alpha,np.float32);p=np.asarray(probability,np.float32)
    if a.ndim!=2 or a.shape!=p.shape or not np.isfinite(a).all() or not np.isfinite(p).all() or a.min()<0 or a.max()>1 or p.min()<0 or p.max()>1:raise ValueError('Invalid independent subject evidence')
    core=a>=.5
    if not core.any():raise ValueError('Missing selected subject')
    support=float(p[core].mean())
    if support<minimum:raise ValueError('Selected subject lacks independent person support')
    return support
