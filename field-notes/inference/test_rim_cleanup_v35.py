import cv2 as cv
import numpy as np
import pytest
from studio_mv_rim_cleanup import prune_background_rim
from studio_mv_isolation_atlas import export_dynamic_atlas
from test_dynamic_isolation_v35 import sequence,FixtureMemory,FixtureMatte,Locator


def test_high_contrast_rim_cleanup_and_core_preservation():
    frame=np.full((180,220,3),230,np.uint8);truth=np.zeros((180,220),np.float32);truth[35:145,60:160]=1;truth[18:35,92:95]=1
    frame[truth>.5]=[20,30,150]
    # Deliberate narrow background leakage plus a thin legitimate strand.
    a=truth.copy();a[42:138,160:165]=1
    out,r=prune_background_rim(frame,a,radius=9)
    assert r['applied'] and np.mean(np.abs(out-truth))<np.mean(np.abs(a-truth))*.1
    assert np.all(out[truth>.5]==1) and np.all(out<=a)
    # Weak color contrast is not enough evidence to remove a boundary.
    same=np.full_like(frame,130);amb,report=prune_background_rim(same,a,radius=9)
    assert not report['applied'] and np.array_equal(amb,a)


def test_rim_budget_and_atlas_option(tmp_path):
    frame=np.full((180,220,3),230,np.uint8);frame[40:140,70:150]=[20,30,150];a=np.zeros((180,220),np.float32);a[34:146,64:156]=1
    out,r=prune_background_rim(frame,a,radius=10)
    assert not r['applied'] and r['proposed_fraction']>.06 and np.array_equal(a,out)
    frames,boxes=sequence();p=tmp_path/'atlas.png';p.write_bytes(b'old')
    with pytest.raises(ValueError,match='rim cleanup'):export_dynamic_atlas(frames,Locator(boxes),FixtureMatte(),memory=FixtureMemory(),object_name='puppet',output=p,rim_radius=13)
    assert p.read_bytes()==b'old'
    r=export_dynamic_atlas(frames,Locator(boxes),FixtureMatte(),memory=FixtureMemory(),object_name='puppet',output=p,rim_radius=9)
    assert r['rim_cleanup'] and p.read_bytes().startswith(b'\x89PNG')
