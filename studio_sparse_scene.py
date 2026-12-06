"""Calibrated two-view sparse structure. Static scene evidence, no metric scale.
Operator-only: use undistorted frames and exclude moving objects/people with masks.
"""
import numpy as np
import cv2 as cv


def solve_matches(first,second,k,width,height,*,with_indices=False):
    a,b,k=map(lambda v:np.asarray(v,dtype=np.float64),(first,second,k))
    if a.ndim!=2 or a.shape!=b.shape or a.shape[1]!=2 or not 32<=len(a)<=4096 or not np.isfinite(a).all() or not np.isfinite(b).all():raise ValueError('Need 32–4096 finite corresponding points')
    if type(width) is not int or type(height) is not int or not 64<=width<=4096 or not 64<=height<=4096:raise ValueError('Invalid frame size')
    if k.shape!=(3,3) or not np.isfinite(k).all() or not np.allclose(k,[[k[0,0],0,k[0,2]],[0,k[1,1],k[1,2]],[0,0,1]]) or not .2*width<=k[0,0]<=10*width or not .2*height<=k[1,1]<=10*height or not 0<=k[0,2]<width or not 0<=k[1,2]<height:raise ValueError('Need known camera intrinsics')
    if any(np.any((p<0)|(p>=np.array([width,height]))) for p in (a,b)):raise ValueError('Points outside image')
    e,mask=cv.findEssentialMat(a,b,k,method=cv.RANSAC,prob=.999,threshold=1.,maxIters=3000)
    if e is None or mask is None:raise ValueError('No stable epipolar geometry')
    keep=mask.ravel()!=0;count=int(keep.sum())
    if count<32 or count/len(a)<.5:raise ValueError('Insufficient consistent correspondences')
    _,hm=cv.findHomography(a[keep],b[keep],cv.RANSAC,2.)
    if hm is not None and np.mean(hm!=0)>=.85:raise ValueError('Planar or rotation-dominated views; no reliable 3D baseline')
    best=None
    for candidate in e.reshape(-1,3,3):
        n,r,t,good=cv.recoverPose(candidate,a,b,k,mask=mask.copy())
        if best is None or n>best[0]:best=(n,r,t,good)
    n,r,t,good=best
    if n<32 or n/count<.75:raise ValueError('Ambiguous camera pose or insufficient parallax')
    indices=np.flatnonzero(good.ravel()!=0)
    a,b=a[indices],b[indices]
    inv=np.linalg.inv(k)
    def normalized(p):return (np.c_[p,np.ones(len(p))]@inv.T)[:,:2]
    u,v=normalized(a),normalized(b);p1=np.c_[np.eye(3),np.zeros(3)];p2=np.c_[r,t]
    x=cv.triangulatePoints(p1,p2,u.T,v.T).T;finite=np.isfinite(x).all(1)&(np.abs(x[:,3])>1e-10)
    indices=indices[finite]
    x,a,b=x[finite],a[finite],b[finite];x=x[:,:3]/x[:,3:4];y=x@r.T+t.ravel()
    def project(p):
        h=p@k.T;return h[:,:2]/np.maximum(h[:,2:],1e-10)
    errors=np.maximum(np.linalg.norm(project(x)-a,axis=1),np.linalg.norm(project(y)-b,axis=1))
    centre=(-r.T@t).ravel();u=x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1e-10);v=x-centre;v/=np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-10)
    parallax=np.degrees(np.arccos(np.clip(np.sum(u*v,axis=1),-1,1)))
    good=(x[:,2]>0)&(y[:,2]>0)&(errors<=2)&(parallax>=.7)&np.isfinite(x).all(1)
    indices=indices[good]
    x,a,b,errors,parallax=x[good],a[good],b[good],errors[good],parallax[good]
    if len(x)<32 or len(x)<.70*n or np.median(parallax)<1.5:raise ValueError('Insufficient well-conditioned triangulation')
    coverage=min(cv.contourArea(cv.convexHull(p.astype(np.float32)))/(width*height) for p in (a,b))
    if coverage<.035:raise ValueError('Scene evidence too spatially concentrated')
    result={'rotation':r.tolist(),'translation_unit':t.ravel().tolist(),'points':x.tolist(),'matches':len(first),'triangulated':len(x),'median_reprojection_px':float(np.median(errors)),'median_parallax_degrees':float(np.median(parallax)),'coverage':float(coverage),'scope':'sparse calibrated static-scene points; unknown metric scale; not a dense mesh or identity model'}
    if with_indices:result['point_indices']=indices.tolist()
    return result


def reconstruct(first,second,k,*,first_mask=None,second_mask=None):
    a,b=np.asarray(first),np.asarray(second)
    if a.shape!=b.shape or a.ndim!=3 or a.shape[2]!=3 or a.dtype!=np.uint8 or b.dtype!=np.uint8 or not 64<=min(a.shape[:2])<=max(a.shape[:2])<=1920:raise ValueError('Need matching bounded BGR frames')
    orb=cv.ORB_create(nfeatures=2500,fastThreshold=10)
    def features(im,mask):
        if mask is not None and (mask.shape!=im.shape[:2] or mask.dtype!=np.uint8):raise ValueError('Invalid static-region mask')
        return orb.detectAndCompute(cv.cvtColor(im,cv.COLOR_BGR2GRAY),mask)
    p,d=features(a,first_mask);q,e=features(b,second_mask)
    if d is None or e is None or min(len(d),len(e))<32:raise ValueError('Insufficient static texture')
    bf=cv.BFMatcher(cv.NORM_HAMMING)
    def ratio(x,y):return {m[0].queryIdx:m[0].trainIdx for m in bf.knnMatch(x,y,k=2) if len(m)==2 and m[0].distance<.75*m[1].distance}
    forward,back=ratio(d,e),ratio(e,d);pairs=[(i,j) for i,j in forward.items() if back.get(j)==i]
    return solve_matches([p[i].pt for i,j in pairs],[q[j].pt for i,j in pairs],k,a.shape[1],a.shape[0])


def main():
    import argparse,json
    from pathlib import Path
    from PIL import Image
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('first',type=Path);p.add_argument('second',type=Path);p.add_argument('output',type=Path)
    for name in ('fx','fy','cx','cy'):p.add_argument('--'+name,type=float,required=True)
    p.add_argument('--first-mask',type=Path);p.add_argument('--second-mask',type=Path);args=p.parse_args()
    def read(path,gray=False):
        if path is None:return None
        if not path.is_file() or path.stat().st_size>32*1024*1024:raise ValueError('Invalid input file')
        with Image.open(path) as im:
            if not 64<=min(im.size)<=max(im.size)<=1920:raise ValueError('Invalid input dimensions')
            a=np.asarray(im.convert('L' if gray else 'RGB'))
        return a if gray else np.ascontiguousarray(a[:,:,::-1])
    k=[[args.fx,0,args.cx],[0,args.fy,args.cy],[0,0,1]]
    result=reconstruct(read(args.first),read(args.second),k,first_mask=read(args.first_mask,True),second_mask=read(args.second_mask,True))
    with args.output.open('x',encoding='utf-8') as f:json.dump(result,f,allow_nan=False,indent=2)


if __name__=='__main__':main()
