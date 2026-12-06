"""Optional local Depth Anything V2 Small, pinned quantized ONNX.
Outputs relative inverse depth (larger = nearer), not metric geometry.
No runtime network access. Explicit pack installation in tools/fetch_depth_model.py.
"""
from pathlib import Path
import hashlib,os
import numpy as np
PIN='f7421df0cc30f121782ab050d42f0a423291dcde'
SHA256='fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d'
SIZE=27258801
NAME='depth-anything-v2-small-q8.onnx'
URL=f'https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/{PIN}/onnx/model_quantized.onnx'
def verify(folder):
    p=Path(folder)/NAME
    if not p.is_file() or p.is_symlink() or p.stat().st_size!=SIZE:raise RuntimeError('Missing or invalid optional depth model')
    with p.open('rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest()
    if h!=SHA256:raise RuntimeError('Depth model checksum mismatch')
    return p

class RelativeDepth:
    def __init__(self,root=None):
        import onnxruntime as ort
        root=root or os.environ.get('SKELLYMOTION_DEPTH_MODELS')
        if not root:raise RuntimeError('Configure the optional verified depth model directory')
        options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(verify(root)),sess_options=options,providers=['CPUExecutionProvider'])
        inputs=self.session.get_inputs();outputs=self.session.get_outputs()
        if len(inputs)!=1 or len(outputs)!=1 or len(inputs[0].shape)!=4:raise RuntimeError('Unexpected depth model tensor contract')
        self.input=inputs[0];self.output=outputs[0].name
        self._last_tensor=None;self._last_raw=None;self.inference_count=0;self.cache_hits=0

    def infer(self,frame):
        """Full-quality inference for compositing. Preview settings never alter this path."""
        return self._infer(frame,518)

    def preview_infer(self,frame):
        """Approximate diagnostic preview; guard very dark images with full inference."""
        import cv2
        if frame.ndim!=3 or frame.shape[2]!=3 or frame.dtype!=np.uint8 or min(frame.shape[:2])<14 or max(frame.shape[:2])>4096:raise ValueError('Depth input must be bounded BGR uint8')
        thumb=cv2.resize(frame,(96,54),interpolation=cv2.INTER_AREA)
        median=float(np.median(cv2.cvtColor(thumb,cv2.COLOR_BGR2GRAY)))
        side=518 if median<20 else 392
        return self._infer(frame,side),dict(preview_only=True,input_long_side=side,median_luma=median)

    def _infer(self,frame,long_side):
        import cv2
        if frame.ndim!=3 or frame.shape[2]!=3 or frame.dtype!=np.uint8:raise ValueError('Depth input must be BGR uint8')
        H,W=frame.shape[:2]
        if min(H,W)<14 or max(H,W)>4096:raise ValueError('Depth image dimensions out of range')
        # Bound work, preserve aspect when dynamic model permits it.
        scale=long_side/max(H,W);h=max(28,round(H*scale/14)*14);w=max(28,round(W*scale/14)*14)
        dims=self.input.shape
        if isinstance(dims[2],int):h=dims[2]
        if isinstance(dims[3],int):w=dims[3]
        image=cv2.cvtColor(cv2.resize(frame,(w,h),interpolation=cv2.INTER_CUBIC),cv2.COLOR_BGR2RGB).astype(np.float32)/255.
        image=(image-np.array([.485,.456,.406],np.float32))/np.array([.229,.224,.225],np.float32)
        tensor=np.ascontiguousarray(image.transpose(2,0,1)[None])
        if self._last_tensor is not None and np.array_equal(tensor,self._last_tensor):
            raw=self._last_raw;self.cache_hits+=1
        else:
            raw=np.asarray(self.session.run([self.output],{self.input.name:tensor})[0],dtype=np.float32).squeeze()
            if raw.ndim!=2 or min(raw.shape)<2 or not np.isfinite(raw).all():raise RuntimeError('Invalid depth model output')
            self._last_tensor=tensor;self._last_raw=raw;self.inference_count+=1
        return cv2.resize(raw,(W,H),interpolation=cv2.INTER_LINEAR)

def normalize(depth):
    if depth.ndim!=2 or not np.isfinite(depth).all():raise ValueError('Invalid relative depth')
    lo,hi=np.percentile(depth,[2,98])
    if hi-lo<1e-6:return np.zeros_like(depth,dtype=np.float32)
    return np.clip((depth-lo)/(hi-lo),0,1).astype(np.float32)

def depth_foreground(depth,surface):
    """Estimate nearer foreground relative to a user-selected surface.
    A robust local plane fit needs enough support; never treat depth as metres.
    The caller must hide/reject the effect when support fails.
    """
    import cv2
    if depth.shape!=surface.shape or depth.ndim!=2 or not np.isfinite(depth).all():raise ValueError('Invalid depth surface')
    d=normalize(depth);support=surface.astype(bool)
    h,w=d.shape;y,x=np.indices(d.shape,dtype=np.float32)
    if support.sum()<128:return None
    a=np.stack([x[support]/w,y[support]/h,np.ones(int(support.sum()),np.float32)],axis=1)
    z=d[support];stride=max(1,len(z)//6000);a=a[::stride];z=z[::stride]
    # Deterministic RANSAC with a majority requirement, then refined fit.
    rng=np.random.default_rng(71);best=None
    for _ in range(72):
        ids=rng.choice(len(z),3,replace=False)
        if abs(np.linalg.det(a[ids]))<1e-5:continue
        coef=np.linalg.solve(a[ids],z[ids])
        fit=np.abs(a@coef-z)<.045
        if best is None or fit.sum()>best.sum():best=fit
    if best is None or best.mean()<.62:return None
    coef=np.linalg.lstsq(a[best],z[best],rcond=None)[0]
    residual=d-(coef[0]*x/w+coef[1]*y/h+coef[2])
    margin=max(.065,float(np.percentile(np.abs((a@coef-z)[best]),95))*2)
    f=np.clip((residual-margin)/.075,0,1);f=f*f*(3-2*f)
    return cv2.GaussianBlur(f,(0,0),.8).astype(np.float32)

def depth_preview(frame,model):
    import cv2
    return np.rint(normalize(model.infer(frame))*255).astype(np.uint8)


class TemporalDepth:
    """Fresh monocular inference plus motion-consistent, affine-aligned prior.

    Relative inverse depth only. No propagation across cuts, no metric scale,
    no assumption that a person mask is a depth map.
    """
    def __init__(self,model,max_side=320,*,lock_scale=False,refine_edges=False):
        if type(lock_scale) is not bool or type(refine_edges) is not bool:raise ValueError('Invalid depth refinement setting')
        self.model=model;self.max_side=max(64,min(518,int(max_side)));self.lock_scale=lock_scale;self.refine_edges=refine_edges
        self.gray=None;self.previous=None

    def reset(self):
        self.gray=None;self.previous=None

    def update(self,frame):
        import cv2 as cv
        h,w=frame.shape[:2]
        scale=min(1.,self.max_side/max(h,w))
        size=(max(14,round(w*scale)),max(14,round(h*scale)))
        small=cv.resize(frame,size,interpolation=cv.INTER_AREA)
        gray=cv.cvtColor(small,cv.COLOR_BGR2GRAY)
        raw=self.model.infer(small)
        if raw.shape!=gray.shape or not np.isfinite(raw).all() or np.ptp(raw)<1e-6:
            self.reset();raise RuntimeError('Unusable relative depth frame')
        depth=normalize(raw)
        info=dict(prior_used=False,consistent_fraction=0.,cut=False,alignment_error=None)
        if self.gray is not None and self.gray.shape==gray.shape:
            change=float(np.mean(np.abs(gray.astype(np.float32)-self.gray)))/255.
            # Large brightness/content change resets temporal history.
            if change>.18:
                info['cut']=True
            else:
                flow=cv.calcOpticalFlowFarneback(gray,self.gray,None,.5,3,15,3,5,1.2,0)
                reverse=cv.calcOpticalFlowFarneback(self.gray,gray,None,.5,3,15,3,5,1.2,0)
                yy,xx=np.indices(gray.shape,dtype=np.float32)
                mx,my=xx+flow[:,:,0],yy+flow[:,:,1]
                old=cv.remap(self.previous,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
                rgb_old=cv.remap(self.gray,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
                back=cv.remap(reverse,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
                valid=(np.linalg.norm(flow+back,axis=2)<1.4)&(np.abs(gray.astype(np.float32)-rgb_old)<20)&(mx>=1)&(mx<gray.shape[1]-2)&(my>=1)&(my<gray.shape[0]-2)
                # Don't borrow through ambiguous texture-free areas or across a
                # depth edge; the current frame remains authoritative there.
                texture=cv.Laplacian(gray,cv.CV_32F)
                textured=cv.blur(np.abs(texture),(7,7))>1.5
                valid &= textured
                info['consistent_fraction']=float(valid.mean())
                if self.lock_scale:
                    from studio_mv_depth_gauge import align_current
                    fit=align_current(depth,old,valid)
                    if fit is None:
                        self.reset();raise ValueError('Insufficient distributed relative-depth scale evidence')
                    depth,metrics=fit;info['scale_lock']=metrics
                elif valid.sum()>=256 and valid.mean()>=.12:
                    x,y=old[valid],depth[valid]
                    qx,qy=np.percentile(x,[15,50,85]),np.percentile(y,[15,50,85])
                    if qx[2]-qx[0]>.08:
                        gain=float((qy[2]-qy[0])/(qx[2]-qx[0]));offset=float(qy[1]-gain*qx[1])
                        if .5<=gain<=2 and abs(offset)<.45:
                            aligned=np.clip(gain*old+offset,0,1)
                            error=np.abs(aligned-depth)
                            residual=float(np.median(error[valid]));info['alignment_error']=residual
                            if residual<.09:
                                edge=np.hypot(cv.Sobel(depth,cv.CV_32F,1,0,ksize=3),cv.Sobel(depth,cv.CV_32F,0,1,ksize=3))
                                weight=.28*np.clip(1-error/.12,0,1)*np.clip(1-edge/.55,0,1)*valid
                                depth=(depth*(1-weight)+aligned*weight).astype(np.float32)
                                info['prior_used']=bool(np.any(weight>0))
        self.gray=gray.copy();self.previous=depth.copy()
        if self.refine_edges:
            from studio_mv_depth_edges import upsample_depth
            result,metrics=upsample_depth(depth,frame,return_report=True);info['edge_refinement']=metrics
            return result,info
        return cv.resize(depth,(w,h),interpolation=cv.INTER_LINEAR),info
