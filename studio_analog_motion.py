"""Conservative camera-motion compensated composition evidence, not segmentation."""
import numpy as np


def residual_motion(gray, cuts, flashes):
    import cv2
    gray=np.asarray(gray,dtype=np.float32)
    if gray.ndim!=3 or not len(gray):raise ValueError('Invalid composition frames')
    h,w=gray.shape[1:];window=cv2.createHanningWindow((w,h),cv2.CV_32F)
    out=np.zeros((max(0,len(gray)-1),w),np.float32);valid=np.ones(len(out),bool)
    blocked={j for t in (*cuts,*flashes) for j in range(t//3-2,t//3+2)}
    compensated=0
    for i,(a,b) in enumerate(zip(gray,gray[1:])):
        if i in blocked:valid[i]=False;continue
        raw=np.abs(b-a);residual=raw
        if min(float(a.std()),float(b.std()))>.04 and raw.mean()>.012:
            (dx,dy),response=cv2.phaseCorrelate(a.copy(),b.copy(),window)
            if response>.65 and np.isfinite([dx,dy]).all() and .7<np.hypot(dx,dy)<min(h,w)*.24:
                matrix=np.float32([[1,0,dx],[0,1,dy]])
                shifted=cv2.warpAffine(a,matrix,(w,h),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT_101)
                test=np.abs(b-shifted);edge=int(np.ceil(max(abs(dx),abs(dy))))+1
                if edge*2<min(h,w) and test[edge:-edge,edge:-edge].mean()<raw[edge:-edge,edge:-edge].mean()*.65:
                    residual=test;residual[:edge]=0;residual[-edge:]=0;residual[:,:edge]=0;residual[:,-edge:]=0;compensated+=1
        out[i]=residual.mean(axis=0)
    return out,valid,compensated
