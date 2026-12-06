import numpy as np
import pytest
from studio_rig_motion import two_bone, plant_feet, world_pose, rotate


def test_chain_lengths_and_reach():
    for target in ([0,-.9,0],[.2,-.6,.1],[0,-2,0],[0,0,0]):
        knee,end,error=two_bone([0,0,0],target,[0,0,1],.5,.48)
        assert np.linalg.norm(knee)==pytest.approx(.5,abs=1e-7)
        assert np.linalg.norm(end-knee)==pytest.approx(.48,abs=1e-7)
        assert error==pytest.approx(np.linalg.norm(end-target))
    assert two_bone([0,0,0],[0,-2,0],[0,0,1],.5,.48)[2]>.99
    with pytest.raises(ValueError):two_bone([0,0,0],[0,-1,0],[0,0,1],0,.5)


def test_planted_feet_and_unrelated_bones():
    rest=np.array([[0,0,0],[0,1,0],[.2,1,0],[.2,.52,.06],[.2,.1,0],[-.2,1,0],[-.2,.52,.06],[-.2,.1,0],[0,1.5,0]])
    parents=[-1,0,1,2,3,1,5,6,1];ident=np.array([0,0,0,1.]);contacts=[(h,k,a,rest[a],[0,0,1],ident) for h,k,a in ((2,3,4),(5,6,7))]
    prior=None
    for angle in np.linspace(-.2,.2,121):
        q=np.tile(ident,(len(rest),1));q[1]=[0,np.sin(angle/2),0,np.cos(angle/2)]
        fixed,errors=plant_feet(q,rest,parents,contacts)
        w,p=world_pose(fixed,rest,parents)
        assert max(errors)<1e-6 and np.allclose(p[[4,7]],rest[[4,7]],atol=1e-6)
        assert np.allclose(w[[4,7]],np.tile(ident,(2,1)),atol=1e-6)
        assert np.allclose(fixed[[0,1,8]],q[[0,1,8]],atol=1e-7)
        assert prior is None or np.max(np.abs(p-prior))<.01
        prior=p
    with pytest.raises(ValueError):plant_feet(q,rest,parents,[contacts[0],contacts[0]])
