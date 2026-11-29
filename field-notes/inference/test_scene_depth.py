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
