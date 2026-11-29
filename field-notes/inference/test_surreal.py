import numpy as np
import pytest
from studio_mv_surreal import radial,warp_environment

def test_radial_and_occlusion():
    bg=np.full((160,240,3),40,np.uint8);s=np.zeros((60,40,3),np.uint8);s[:]=(0,0,240);a=np.zeros((60,40),np.float32);a[8:52,12:28]=1
    out=radial(bg,s,a,copies=4,radius=.24,height=.22)
    assert out[42,120,2]>200 and out[80,158,2]>200
    assert np.array_equal(out[0,0],bg[0,0]);assert np.array_equal(out[80,120],bg[80,120])
    occ=np.zeros(bg.shape[:2],np.float32);occ[:80]=1
    masked=radial(bg,s,a,copies=4,radius=.24,height=.22,foreground=occ)
    assert np.array_equal(masked[:80],bg[:80]);assert np.array_equal(masked[80:],out[80:])
    assert not np.array_equal(out,radial(bg,s,a,copies=4,radius=.24,height=.22,phase=.3))

def test_invalid_and_warp():
    bg=np.tile(np.arange(240,dtype=np.uint8)[None,:,None],(160,1,3));a=np.ones(bg.shape[:2],np.float32)
    assert np.array_equal(warp_environment(bg,0),bg)
    assert np.any(warp_environment(bg,.2)!=bg)
    with pytest.raises(ValueError):radial(bg,bg,a)
    with pytest.raises(ValueError):radial(bg,bg,a,copies=13)
    with pytest.raises(ValueError):warp_environment(bg,float('nan'))

def test_gate_fails_closed():
    from studio_mv_surreal import ShotGate
    f=np.full((100,100,3),50,np.uint8);a=np.zeros((100,100),np.float32);a[20:80,35:65]=1
    g=ShotGate();assert g.check(f,a);assert g.check(f,np.roll(a,2,axis=1))
    assert not g.check(255-f,a);assert not g.check(f,a)
    g=ShotGate();assert g.check(f,a);assert not g.check(f,None)
