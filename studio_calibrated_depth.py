"""Rectified stereo surface depth from calibrated cameras in common baseline units.
Invalid/occluded pixels remain NaN. No monocular metric-depth claims.
"""
import cv2 as cv
import numpy as np


def reconstruct(left,right,k,rotation,translation,*,near,far):
    a,b=np.asarray(left),np.asarray(right);k=np.asarray(k,dtype=float);r=np.asarray(rotation,dtype=float);t=np.asarray(translation,dtype=float).reshape(-1)
    if a.shape!=b.shape or a.ndim!=3 or a.shape[2]!=3 or a.dtype!=np.uint8 or b.dtype!=np.uint8:raise ValueError('Expected matching BGR stereo frames')
    h,w=a.shape[:2]
    if not 128<=min(w,h)<=max(w,h)<=1920 or k.shape!=(3,3) or not np.isfinite(k).all() or not np.allclose(k,[[k[0,0],0,k[0,2]],[0,k[1,1],k[1,2]],[0,0,1]]) or not .2*w<=k[0,0]<=10*w or not .2*h<=k[1,1]<=10*h or not 0<=k[0,2]<w or not 0<=k[1,2]<h:raise ValueError('Invalid stereo calibration')
    if r.shape!=(3,3) or t.shape!=(3,) or not np.isfinite(r).all() or not np.isfinite(t).all() or not np.allclose(r.T@r,np.eye(3),atol=1e-5) or not np.isclose(np.linalg.det(r),1,atol=1e-5) or not .001<=np.linalg.norm(t)<=100 or not np.isfinite([near,far]).all() or not .01<=near<far<=10000:raise ValueError('Invalid stereo pose or depth interval')
    # Explicit column vectors avoid version-dependent OpenCV input shape inference.
    distortion=np.zeros((5,1),dtype=np.float64)
    r1,r2,p1,p2,q,roi1,roi2=cv.stereoRectify(k,distortion,k,distortion,(w,h),r,t.reshape(3,1),flags=cv.CALIB_ZERO_DISPARITY,alpha=0)
    if abs(p2[1,3])>abs(p2[0,3]):raise ValueError('Vertical stereo baseline not supported')
    # Signed disparity in rectified cameras; either camera order is supported.
    d0,d1=sorted((-p2[0,3]/near,-p2[0,3]/far));minimum=int(np.floor(d0))-2;maximum=int(np.ceil(d1))+2;count=max(16,16*((maximum-minimum+15)//16))
    if count>min(256,w//2) or min(abs(d0),abs(d1))<.25 or max(abs(d0),abs(d1))>=w*.45:raise ValueError('Stereo search interval outside bounded budget')
    def rectify(im,rr,pp):
        mx,my=cv.initUndistortRectifyMap(k,None,rr,pp[:,:3],(w,h),cv.CV_32FC1);return cv.remap(im,mx,my,cv.INTER_LINEAR)
    ga,gb=[cv.cvtColor(im,cv.COLOR_BGR2GRAY) for im in (rectify(a,r1,p1),rectify(b,r2,p2))]
    def match(x,y,m):return cv.StereoSGBM_create(minDisparity=m,numDisparities=count,blockSize=5,P1=8*25,P2=32*25,disp12MaxDiff=1,uniquenessRatio=12,speckleWindowSize=60,speckleRange=2,mode=cv.STEREO_SGBM_MODE_SGBM_3WAY).compute(x,y).astype(np.float32)/16
    right_min=-minimum-count+1;dl,dr=match(ga,gb,minimum),match(gb,ga,right_min)
    yy,xx=np.indices((h,w));rx=np.rint(xx-dl).astype(int);safe=np.clip(rx,0,w-1);rr=dr[yy,safe]
    valid=(dl>=minimum)&(rr>=right_min)&(rx>=0)&(rx<w)&(np.abs(dl+rr)<=1.)
    for roi,x in ((roi1,xx),(roi2,rx)):
        u,v,rw,rh=roi;valid&=(x>=u)&(x<u+rw)&(yy>=v)&(yy<v+rh)
    f=ga.astype(np.float32);mean=cv.boxFilter(f,-1,(7,7));variance=cv.boxFilter(f*f,-1,(7,7))-mean*mean;valid&=variance>20
    xyz=cv.reprojectImageTo3D(dl,q);z=xyz[:,:,2];valid&=np.isfinite(xyz).all(2)&(z>=near)&(z<=far)
    xyz=xyz@r1.astype(np.float32);xyz[~valid]=np.nan
    if valid.sum()<max(100,.01*w*h):raise ValueError('Insufficient consistent textured stereo depth')
    return {'points':xyz,'valid':valid,'rectified_left':rectify(a,r1,p1),'coverage':float(valid.mean()),'scope':'calibrated visible surfaces in first-camera coordinates, units of supplied translation; not a closed mesh'}
