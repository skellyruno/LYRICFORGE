"""Experimental local visual retrieval for explicitly enrolled fictional characters/props.
No person identity, face recognition, automatic crop detection, or cross-shot tracking.
"""
import hashlib
import math
import os
from pathlib import Path
import cv2 as cv
import numpy as np

PIN='08c606e3123472a388efa59181b677d428f69bbd'
SHA256='7cfc69bd1874d20b9dbecdab057f21aeac7b90c2f560bd0fb66af86c78024f62'
SIZE=24427763
NAME='dinov2-small-q8.onnx'
URL=f'https://huggingface.co/onnx-community/dinov2-small-ONNX/resolve/{PIN}/onnx/model_quantized.onnx'


def verify(root):
    p=Path(root)/NAME
    if p.is_symlink() or not p.is_file() or p.stat().st_size!=SIZE:raise RuntimeError('Missing or invalid optional object embedding model')
    with p.open('rb') as f:actual=hashlib.file_digest(f,'sha256').hexdigest()
    if actual!=SHA256:raise RuntimeError('Object model checksum mismatch')
    return p


def tensor(image,side=224):
    if image.dtype!=np.uint8 or image.ndim!=3 or image.shape[2] not in (3,4) or min(image.shape[:2])<16 or max(image.shape[:2])>4096 or side not in (224,518):raise ValueError('Invalid object crop')
    if image.shape[2]==4:
        support=image[:,:,3]>16
        if support.sum()<64:raise ValueError('Empty object crop')
        y,x=np.where(support);image=image[y.min():y.max()+1,x.min():x.max()+1]
        a=image[:,:,3:4].astype(np.float32)/255;image=np.rint(image[:,:,:3]*a+127*(1-a)).astype(np.uint8)
    h,w=image.shape[:2];scale=side/max(h,w);nw,nh=max(1,round(w*scale)),max(1,round(h*scale))
    crop=cv.resize(image,(nw,nh),interpolation=cv.INTER_AREA if scale<1 else cv.INTER_CUBIC)
    square=np.full((side,side,3),127,np.uint8);x,y=(side-nw)//2,(side-nh)//2;square[y:y+nh,x:x+nw]=crop
    rgb=cv.cvtColor(square,cv.COLOR_BGR2RGB).astype(np.float32)/255
    rgb=(rgb-np.array([.485,.456,.406],np.float32))/np.array([.229,.224,.225],np.float32)
    return np.ascontiguousarray(rgb.transpose(2,0,1)[None])


def unit(v):
    v=np.asarray(v,dtype=np.float32)
    if v.ndim!=1 or not np.isfinite(v).all() or not 2<=len(v)<=4096:raise ValueError('Invalid object embedding')
    norm=float(np.linalg.norm(v))
    if norm<1e-6:raise ValueError('Empty object embedding')
    return v/norm


class ObjectEncoder:
    def __init__(self,root=None):
        import onnxruntime as ort
        root=root or os.environ.get('SKELLYMOTION_OBJECT_MODELS')
        if not root:raise RuntimeError('Configure optional verified object model directory')
        opt=ort.SessionOptions();opt.intra_op_num_threads=2;opt.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(verify(root)),sess_options=opt,providers=['CPUExecutionProvider'])
        inputs=self.session.get_inputs();outputs={x.name:x for x in self.session.get_outputs()}
        if len(inputs)!=1 or inputs[0].name!='pixel_values' or len(inputs[0].shape)!=4 or inputs[0].type!='tensor(float)':raise RuntimeError('Unexpected object model input')
        self.input=inputs[0];dims=self.input.shape;self.side=dims[2] if isinstance(dims[2],int) else 224
        if self.side not in (224,518) or (isinstance(dims[3],int) and dims[3]!=self.side):raise RuntimeError('Unsupported object input shape')
        self.output='last_hidden_state' if 'last_hidden_state' in outputs else 'pooler_output'
        if self.output not in outputs:raise RuntimeError('Unexpected object model output')

    def embed(self,image):
        value=np.asarray(self.session.run([self.output],{self.input.name:tensor(image,self.side)})[0],np.float32)
        if self.output=='last_hidden_state':
            if value.ndim!=3 or value.shape[0]!=1 or value.shape[2]!=384 or value.shape[1]<2:raise RuntimeError('Invalid object token shape')
            value=value[0,0]
        else:
            if value.shape!=(1,384):raise RuntimeError('Invalid pooled object shape')
            value=value[0]
        return unit(value)


class CalibratedObjectMemory:
    """Explicit multi-view prototypes with disjoint positive and hard-negative calibration.
    Threshold set from observed calibration gap; no acceptance until separable.
    Calibration is not independent test accuracy; callers must hold out further footage.
    """
    def __init__(self,encoder):self.encoder=encoder;self.gallery={};self.policy={}

    def enroll(self,name,views):
        if not isinstance(name,str) or not name.strip() or len(name)>80 or len(self.gallery)>=16 or name in self.gallery or not 2<=len(views)<=12:raise ValueError('Invalid object enrollment')
        self.gallery[name]=np.stack([unit(self.encoder.embed(v)) for v in views]);self.policy.clear()

    def _score(self,name,v):return float(np.max(self.gallery[name]@v))

    def calibrate(self,name,positive,negative):
        if name not in self.gallery or not 3<=len(positive)<=32 or not 3<=len(negative)<=64:raise ValueError('Need separate positive and negative calibration crops')
        self.policy.pop(name,None)
        p=[unit(self.encoder.embed(v)) for v in positive];n=[unit(self.encoder.embed(v)) for v in negative]
        # Identical enrolled embeddings must not be used as positive calibration.
        if any(self._score(name,v)>.99999 for v in p):raise ValueError('Calibration positives duplicate enrollment')
        low=min(self._score(name,v) for v in p);high=max(self._score(name,v) for v in n)
        if low-high<.06:raise ValueError('Object calibration not separable')
        self.policy[name]={'threshold':(low+high)/2,'positive_floor':low,'negative_ceiling':high}
        return dict(self.policy[name])

    def query(self,crop):
        if not self.policy:return None
        v=unit(self.encoder.embed(crop));ranked=sorted(((name,self._score(name,v)) for name in self.gallery),key=lambda x:(-x[1],x[0]));name,score=ranked[0]
        if name not in self.policy or score<self.policy[name]['threshold'] or (len(ranked)>1 and score-ranked[1][1]<.04):return None
        return {'object':name,'score':score,'threshold':self.policy[name]['threshold']}
