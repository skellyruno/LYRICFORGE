import json
import struct
import numpy as np
import pytest
import rig


@pytest.fixture(scope='module')
def meshes():
    return rig.make_character()


def test_bind_pose_and_skin_weights(meshes):
    rest=np.repeat(np.array([[0,0,0,1]],np.float32),len(rig.BONES),axis=0)
    ident,_=rig.transforms(rest)
    assert np.allclose(ident,np.eye(4),atol=1e-6)
    assert len(rig.BONES)==18 and len(meshes)==14
    for m in meshes:
        n=len(m['vertices']);assert m['joints'].shape==m['weights'].shape==(n,4)
        assert m['joints'].dtype==np.uint16 and m['joints'].max()<len(rig.BONES)
        assert np.all(m['weights']>=0) and np.allclose(m['weights'].sum(1),1,atol=1e-6)
        assert m['faces'].max()<n and np.allclose(rig.deform(m,ident)[0],m['vertices'],atol=1e-6)
    coat=next(m for m in meshes if m['name']=='weighted folded coat and sleeves')
    assert np.sum((coat['weights']>.05).sum(1)>1)>1000


def test_continuous_pose_and_joint_lengths(meshes):
    for t in (0,1.5,3,4.5,6,7.5,9):
        q=rig.pose(t);assert np.allclose(np.linalg.norm(q,axis=1),1,atol=1e-6)
        m,w=rig.transforms(q)
        for i,(_,p,_) in enumerate(rig.BONES):
            if p>=0:
                assert np.linalg.norm(w[i,:3,3]-w[p,:3,3])==pytest.approx(np.linalg.norm(rig.REST[i]-rig.REST[p]),abs=1e-5)
        for mesh in meshes:
            v,n=rig.deform(mesh,m);assert np.isfinite(v).all() and np.isfinite(n).all()
    for cut in (3,6):
        a,b=[rig.transforms(rig.pose(t))[1] for t in (cut-1/30,cut)]
        assert np.max(np.abs(a-b))<.08
    glove=next(m for m in meshes if m['name']=='R articulated glove')
    v,_=rig.deform(glove,rig.transforms(rig.pose(4.5))[0])
    assert np.linalg.norm(v-glove['vertices'],axis=1).max()>.4


def test_glb_buffer_and_animation_contract(meshes,tmp_path):
    p=tmp_path/'rig.glb';rig.export_glb(meshes,p);b=p.read_bytes()
    magic,version,size=struct.unpack_from('<4sII',b)
    assert magic==b'glTF' and version==2 and size==len(b)
    n,tag=struct.unpack_from('<I4s',b,12);assert tag==b'JSON'
    j=json.loads(b[20:20+n]);sz,tag=struct.unpack_from('<I4s',b,20+n)
    assert tag==b'BIN\0' and sz==j['buffers'][0]['byteLength']
    assert len(j['skins'][0]['joints'])==18 and len(j['animations'][0]['channels'])==18
    for a in j['accessors']:
        v=j['bufferViews'][a['bufferView']];count={'SCALAR':1,'VEC3':3,'VEC4':4,'MAT4':16}[a['type']];stride={5123:2,5125:4,5126:4}[a['componentType']]
        assert v['byteLength']==count*stride*a['count'] and v['byteOffset']+v['byteLength']<=sz
        for key in ('min','max'):
            if key in a:assert isinstance(a[key],list) and len(a[key])==count and np.isfinite(a[key]).all()
    clock=j['accessors'][j['animations'][0]['samplers'][0]['input']]
    assert clock['min']==[0.0] and clock['max']==[9.0]
    import trimesh
    assert len(trimesh.load(p,force='scene').geometry)==len(meshes)


def test_real_offscreen_pose_preview(meshes,tmp_path):
    from render_rig import Render
    from PIL import Image
    r=Render(meshes,640,360)
    try:
        a,b=r.frame(4),r.frame(5)
        assert a.shape==b.shape==(360,640,3) and a.std()>8
        assert np.abs(a.astype(float)-b).mean()>1
        Image.fromarray(a).save(tmp_path/'actual-rig.png')
    finally:r.close()

def test_actual_performance_foot_contacts():
    from studio_rig_motion import world_pose
    parents=[p for _,p,_ in rig.BONES];ankles=[rig.NAMES[s+'_ankle'] for s in ('L','R')]
    legs={rig.NAMES[s+'_'+joint] for s in ('L','R') for joint in ('thigh','knee','ankle')}
    nonlegs=[i for i in range(len(parents)) if i not in legs]
    for frame in range(271):
        before=rig.pose(frame/30,foot_lock=False);after=rig.pose(frame/30)
        w,p=world_pose(after,rig.REST,parents)
        assert np.max(np.linalg.norm(p[ankles]-rig.REST[ankles],axis=1))<1e-5
        assert np.allclose(w[ankles],[[0,0,0,1]]*2,atol=1e-6)
        assert np.array_equal(before[nonlegs],after[nonlegs])
