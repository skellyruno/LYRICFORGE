"""Depth-connected contact shadow receiver, for explicitly planted artwork.
Relative-depth evidence only; not a ground-plane or 3D physics solver.
"""
import cv2 as cv
import numpy as np


def receiver(depth, level, footprints, origin, subject_size):
    """Require all visible support points to meet one connected depth region.

    Coordinates refer to the receiver ROI. Footprints are local sprite pixels.
    Reject weak contact rather than shading detached same-depth objects.
    """
    d=np.asarray(depth,np.float32)
    if d.ndim!=2 or min(d.shape)<2 or not np.isfinite(d).all() or d.min()<0 or d.max()>1 or not np.isfinite(level) or not 0<=level<=1:
        raise ValueError('Invalid contact receiver depth')
    if not footprints:raise ValueError('No supported contact silhouette')
    h,w=d.shape;left,top=origin;th,tw=subject_size
    # Connected only through depth compatible with the explicit reference.
    eligible=(np.abs(d-level)<=.065).astype(np.uint8)
    count,labels,stats,_=cv.connectedComponentsWithStats(eligible,connectivity=4)
    chosen=None;scores=[]
    for cx,cy,width,_ in footprints:
        x=round(left+cx);y=round(top+cy)
        rx=max(2,round(width*.65));ry=max(2,round(th*.025))
        # Probe immediately below the silhouette, not the artwork interior.
        if y<0 or y+ry>=h or x-rx<0 or x+rx>=w:raise ValueError('Contact probe outside receiver')
        patch=labels[y:y+ry+1,x-rx:x+rx+1]
        if patch.size<9:raise ValueError('Contact probe outside receiver')
        votes=np.bincount(patch.ravel(),minlength=count);votes[0]=0
        k=int(votes.argmax());score=float(votes[k]/patch.size)
        if not k or score<.55 or stats[k,cv.CC_STAT_AREA]<max(32,patch.size):raise ValueError('Insufficient connected contact support')
        if chosen is not None and chosen!=k:raise ValueError('Contact points disagree on receiver')
        chosen=k;scores.append(score)
    region=(labels==chosen).astype(np.uint8)
    # Feather inside the receiver only; never leak into another component.
    feather=np.minimum(cv.distanceTransform(region,cv.DIST_L2,3)/2.,1.).astype(np.float32)
    return feather,dict(min_foot_support=min(scores),receiver_fraction=float(region.mean()),footprints=len(scores))
