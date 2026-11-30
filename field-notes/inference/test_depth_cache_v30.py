import os
import numpy as np
import pytest

def test_exact_depth_cache_real():
    root=os.environ.get('SKELLYMOTION_DEPTH_MODELS')
    if not root:pytest.skip('Pinned optional depth model unavailable')
    from studio_scene_depth import RelativeDepth
    rng=np.random.default_rng(30);im=rng.integers(0,256,(180,320,3),np.uint8);other=im.copy();other[30:80,30:80]=0
    model=RelativeDepth(root);a=model.infer(im);b=model.infer(im.copy());assert np.array_equal(a,b) and model.inference_count==1 and model.cache_hits==1
    c=model.infer(other);assert model.inference_count==2 and not np.array_equal(a,c)
    d=model.infer(im);assert np.array_equal(a,d) and model.inference_count==3

