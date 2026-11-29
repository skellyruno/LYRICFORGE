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

    def infer(self,frame):
        import cv2
        if frame.ndim!=3 or frame.shape[2]!=3 or frame.dtype!=np.uint8:raise ValueError('Depth input must be BGR uint8')
        H,W=frame.shape[:2]
        if min(H,W)<14 or max(H,W)>4096:raise ValueError('Depth image dimensions out of range')
        # Bound work, preserve aspect when dynamic model permits it.
        scale=518/max(H,W);h=max(28,round(H*scale/14)*14);w=max(28,round(W*scale/14)*14)
        dims=self.input.shape
        if isinstance(dims[2],int):h=dims[2]
        if isinstance(dims[3],int):w=dims[3]
        image=cv2.cvtColor(cv2.resize(frame,(w,h),interpolation=cv2.INTER_CUBIC),cv2.COLOR_BGR2RGB).astype(np.float32)/255.
        image=(image-np.array([.485,.456,.406],np.float32))/np.array([.229,.224,.225],np.float32)
        tensor=np.ascontiguousarray(image.transpose(2,0,1)[None])
        raw=np.asarray(self.session.run([self.output],{self.input.name:tensor})[0],dtype=np.float32).squeeze()
        if raw.ndim!=2 or min(raw.shape)<2 or not np.isfinite(raw).all():raise RuntimeError('Invalid depth model output')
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
