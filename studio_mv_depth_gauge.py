"""Optional shot-relative inverse-depth scale alignment; not metric depth."""
import cv2 as cv
import numpy as np


def align_current(current, previous_warped, valid):
    """Fit current to transported prior with distributed, robust correspondences.
    Return None on insufficient evidence; never silently extrapolate a scale lock.
    """
    a=np.asarray(current,np.float32);b=np.asarray(previous_warped,np.float32);v=np.asarray(valid,bool)
    if a.ndim!=2 or a.shape!=b.shape or a.shape!=v.shape or not np.isfinite(a).all() or not np.isfinite(b).all():raise ValueError('Invalid depth alignment arrays')
    h,w=a.shape
    # Exclude saturated endpoints, depth discontinuities and weakly distributed evidence.
    v=v&(a>.025)&(a<.975)&(b>.025)&(b<.975)
    for d in (a,b):
        edge=np.hypot(cv.Sobel(d,cv.CV_32F,1,0,ksize=3),cv.Sobel(d,cv.CV_32F,0,1,ksize=3));v&=edge<.40
    if v.sum()<256 or v.mean()<.12:return None
    quadrants=[v[:h//2,:w//2],v[:h//2,w//2:],v[h//2:,:w//2],v[h//2:,w//2:]]
    if sum(q.mean()>=.05 for q in quadrants)<3:return None
    x,y=a[v],b[v];stride=max(1,len(x)//6000);x=x[::stride];y=y[::stride]
    qx,qy=np.percentile(x,[15,50,85]),np.percentile(y,[15,50,85])
    if min(qx[2]-qx[0],qy[2]-qy[0])<.10:return None
    gain=float((qy[2]-qy[0])/(qx[2]-qx[0]));offset=float(qy[1]-gain*qx[1]);design=np.column_stack((x,np.ones_like(x)))
    for _ in range(3):
        inliers=np.abs(gain*x+offset-y)<.075
        if inliers.mean()<.65:return None
        gain,offset=map(float,np.linalg.lstsq(design[inliers],y[inliers],rcond=None)[0])
    error=np.abs(gain*x+offset-y);inliers=error<.075
    if inliers.mean()<.75 or np.median(error)>.035 or not .65<=gain<=1.55 or abs(offset)>.25:return None
    adjusted=gain*a+offset
    # Reject large saturation changes, rather than flattening genuine depth gradients.
    if np.mean((adjusted<-.06)|(adjusted>1.06))>.08:return None
    return np.clip(adjusted,0,1).astype(np.float32),dict(gain=gain,offset=offset,inlier_fraction=float(inliers.mean()),median_error=float(np.median(error)))
