from pathlib import Path
import time
import numpy as np
import cv2
from studio_scene_depth import RelativeDepth,verify,depth_foreground,normalize

def test_depth_plane_and_rejection():
    y,x=np.indices((180,320),dtype=np.float32)
    depth=2.+x*.01+y*.015;depth[55:125,130:190]+=3
    surface=np.zeros_like(depth,dtype=bool);surface[20:160,50:270]=True
    m=depth_foreground(depth,surface);assert m is not None
    assert m[90,155]>.95 and m[90,100]<.01
    assert depth_foreground(depth,np.zeros_like(surface)) is None
    assert not normalize(np.ones_like(depth)).any()

def test_pinned_real_inference():
    root=Path('depth-models');assert verify(root).is_file()
    model=RelativeDepth(root)
    # Real model inference on an authored geometric scene; not an accuracy benchmark.
    f=np.full((270,480,3),130,np.uint8)
    cv2.rectangle(f,(0,180),(479,269),(70,75,80),-1)
    cv2.rectangle(f,(180,70),(300,225),(30,55,170),-1)
    cv2.circle(f,(365,180),60,(50,150,45),-1)
    start=time.perf_counter();raw=model.infer(f);elapsed=time.perf_counter()-start
    assert raw.shape==f.shape[:2] and np.isfinite(raw).all() and np.ptp(raw)>1e-4
    gray=np.rint(normalize(raw)*255).astype(np.uint8)
    cv2.imwrite('depth-model-proof.jpg',np.concatenate([f,cv2.cvtColor(gray,cv2.COLOR_GRAY2BGR)],axis=1))
    print(f'Depth CPU inference: {elapsed:.3f}s; range {raw.min():.4f}..{raw.max():.4f}')


def test_temporal_depth_consistency_and_cut():
    from studio_scene_depth import TemporalDepth
    rng=np.random.default_rng(42);f=rng.integers(30,170,(120,200,3),dtype=np.uint8)
    f=cv2.GaussianBlur(f,(5,5),.8)
    class Fixture:
        calls=0
        def infer(self,frame):
            self.calls+=1
            y,x=np.indices(frame.shape[:2],dtype=np.float32)
            return (1.+x/frame.shape[1]+.2*y/frame.shape[0])*(1+.1*self.calls)+self.calls*.2
    model=Fixture();temporal=TemporalDepth(model)
    a,info=temporal.update(f);assert not info['prior_used']
    b,info=temporal.update(f);assert info['prior_used'] and info['consistent_fraction']>.5
    assert np.mean(abs(a-b))<1e-5
    c,info=temporal.update(np.full_like(f,245));assert info['cut'] and not info['prior_used']
    assert model.calls==3

def test_real_depth_temporal_inference():
    from studio_scene_depth import TemporalDepth
    from skimage.data import astronaut
    f=cv2.resize(cv2.cvtColor(astronaut(),cv2.COLOR_RGB2BGR),(320,320))
    model=RelativeDepth(Path('depth-models'));temporal=TemporalDepth(model)
    panels=[];stats=[]
    for i in range(4):
        moved=cv2.warpAffine(f,np.float32([[1,0,i*2],[0,1,i]]),(320,320),borderMode=cv2.BORDER_REFLECT)
        start=time.perf_counter();depth,info=temporal.update(moved);stats.append(dict(info,seconds=time.perf_counter()-start))
        assert depth.shape==moved.shape[:2] and np.isfinite(depth).all() and np.ptp(depth)>.1
        panels.append(np.concatenate([moved,cv2.cvtColor(np.rint(depth*255).astype(np.uint8),cv2.COLOR_GRAY2BGR)],axis=1))
    cv2.imwrite('depth-temporal-proof.jpg',np.concatenate(panels,axis=0))
    import json
    Path('depth-temporal-metrics.json').write_text(json.dumps(stats,indent=2))
    print('Real image temporal depth:',stats)
