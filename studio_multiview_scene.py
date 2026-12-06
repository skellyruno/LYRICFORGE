"""Bounded calibrated static multiview reconstruction, one common scale.
No inferred calibration, dynamic-scene reconstruction or invented metric units.
"""
import cv2 as cv
import numpy as np
from studio_sparse_scene import solve_matches


def solve_tracks(tracks,k,width,height):
    a=np.asarray(tracks,dtype=np.float64);k=np.asarray(k,dtype=np.float64)
    if a.ndim!=3 or a.shape[2]!=2 or not 3<=len(a)<=12 or not 32<=a.shape[1]<=2500:raise ValueError('Need 3–12 views and 32–2500 feature tracks')
    visible=np.isfinite(a).all(2)
    if np.isinf(a).any() or np.any(np.isfinite(a).any(2)!=visible) or np.any((a[visible]<0)|(a[visible]>=np.array([width,height]))):raise ValueError('Invalid visible track coordinates')
    # First and last views establish a single baseline, not independently scaled pairs.
    common=np.flatnonzero(visible[0]&visible[-1]);seed=solve_matches(a[0,common],a[-1,common],k,width,height,with_indices=True)
    ids=common[seed['point_indices']];x=np.asarray(seed['points']);obs=a[:,ids]
    poses=[(np.eye(3),np.zeros(3))];accepted=[np.ones(len(x),bool)]
    for view in obs[1:-1]:
        valid=np.isfinite(view).all(1);indices=np.flatnonzero(valid)
        if len(indices)<32:raise ValueError('Insufficient common landmarks in an intermediate view')
        ok,r,t,inliers=cv.solvePnPRansac(x[indices],view[indices],k,None,iterationsCount=1500,reprojectionError=2.,confidence=.999,flags=cv.SOLVEPNP_EPNP)
        if not ok or inliers is None or len(inliers)<32 or len(inliers)<.6*len(indices):raise ValueError('Intermediate camera pose is unreliable')
        ii=indices[inliers.ravel()];r,t=cv.solvePnPRefineLM(x[ii],view[ii],k,None,r,t);r=cv.Rodrigues(r)[0];t=t.ravel()
        y=x[ii]@r.T+t;h=y@k.T;error=np.linalg.norm(h[:,:2]/np.maximum(h[:,2:],1e-9)-view[ii],axis=1)
        ii=ii[(y[:,2]>0)&(error<=2.)]
        if len(ii)<32 or len(ii)<.6*len(indices) or cv.contourArea(cv.convexHull(view[ii].astype(np.float32)))/(width*height)<.035:raise ValueError('Intermediate view lacks spatially distributed inliers')
        mask=np.zeros(len(x),bool);mask[ii]=True;accepted.append(mask);poses.append((r,t))
    poses.append((np.asarray(seed['rotation']),np.asarray(seed['translation_unit'])));accepted.append(np.ones(len(x),bool));accepted=np.asarray(accepted)
    # Refine each landmark against all accepted image observations; never accept a worse solution.
    proj=np.stack([k@np.c_[r,t] for r,t in poses]);xyz=[];survivors=[];errors=[];observations=[]
    def residual(p,uv,mat):
        h=mat@np.r_[p,1.];return np.linalg.norm(h[:,:2]/np.maximum(h[:,2:],1e-9)-uv,axis=1) if np.all(h[:,2]>0) else np.full(len(uv),np.inf)
    for i,point in enumerate(x):
        good=accepted[:,i];uv=obs[good,i];mat=proj[good]
        if len(uv)<3:continue
        rows=np.stack([uv[:,0,None]*mat[:,2]-mat[:,0],uv[:,1,None]*mat[:,2]-mat[:,1]],1).reshape(-1,4)
        _,_,v=np.linalg.svd(rows,full_matrices=False);h=v[-1];before=residual(point,uv,mat)
        if abs(h[3])>1e-10:
            p=h[:3]/h[3];after=residual(p,uv,mat)
            if np.linalg.norm(after)<np.linalg.norm(before):point,before=p,after
        if not np.isfinite(before).all() or np.max(before)>2:continue
        xyz.append(point.tolist());survivors.append(int(ids[i]));errors.extend(before.tolist());observations.append(int(good.sum()))
    if len(xyz)<32 or len(xyz)<.6*len(x):raise ValueError('Insufficient landmarks confirmed across three or more views')
    confirmed=np.isin(ids,survivors)
    cameras=[]
    for (r,t),mask in zip(poses,accepted):
        count=int(np.sum(mask&confirmed))
        if count<32:raise ValueError('Camera lost shared reconstruction support')
        cameras.append({'rotation':r.tolist(),'translation':t.tolist(),'center':(-r.T@t).tolist(),'confirmed':count})
    return {'cameras':cameras,'points':xyz,'track_indices':survivors,'observations':observations,'median_reprojection_px':float(np.median(errors)),'p95_reprojection_px':float(np.percentile(errors,95)),'scope':'sparse static structure in first-camera coordinates; first-to-last baseline = 1; metric scale unknown'}


def reconstruct(frames,k,*,masks=None):
    frames=list(frames)
    if not 3<=len(frames)<=12:raise ValueError('Choose 3–12 calibrated frames')
    shape=frames[0].shape
    if len(shape)!=3 or shape[2]!=3 or not 64<=min(shape[:2])<=max(shape[:2])<=1920 or any(f.shape!=shape or f.dtype!=np.uint8 for f in frames):raise ValueError('Need matching bounded BGR frames')
    masks=[None]*len(frames) if masks is None else list(masks)
    if len(masks)!=len(frames) or any(m is not None and (m.shape!=shape[:2] or m.dtype!=np.uint8) for m in masks):raise ValueError('Invalid static-region masks')
    orb=cv.ORB_create(nfeatures=2500,fastThreshold=10);features=[orb.detectAndCompute(cv.cvtColor(f,cv.COLOR_BGR2GRAY),m) for f,m in zip(frames,masks)]
    p,d=features[0]
    if d is None or len(d)<32:raise ValueError('Insufficient reference texture')
    tracks=np.full((len(frames),len(p),2),np.nan);tracks[0]=[v.pt for v in p];bf=cv.BFMatcher(cv.NORM_HAMMING)
    def ratio(x,y):return {m[0].queryIdx:m[0].trainIdx for m in bf.knnMatch(x,y,k=2) if len(m)==2 and m[0].distance<.75*m[1].distance}
    for i,(q,e) in enumerate(features[1:],1):
        if e is None or len(e)<32:raise ValueError('Insufficient intermediate texture')
        f,b=ratio(d,e),ratio(e,d)
        for u,v in f.items():
            if b.get(v)==u:tracks[i,u]=q[v].pt
    return solve_tracks(tracks,k,shape[1],shape[0])


def project_points(points,camera,k):
    """Project authored world anchors in the reconstruction's baseline units."""
    x=np.asarray(points,dtype=float);r=np.asarray(camera['rotation']);t=np.asarray(camera['translation']);k=np.asarray(k)
    if x.ndim!=2 or x.shape[1]!=3 or not 1<=len(x)<=4096 or not np.isfinite(x).all():raise ValueError('Invalid 3D anchors')
    y=x@r.T+t
    if np.any(y[:,2]<=.001):raise ValueError('Anchor behind camera')
    h=y@k.T;return h[:,:2]/h[:,2:]
