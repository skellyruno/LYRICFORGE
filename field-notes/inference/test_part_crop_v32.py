import numpy as np
import pytest
from studio_mv_part_crop_memory import PartCropMemory
from studio_mv_object_matte import isolate_shot
from studio_mv_isolation_atlas import export_isolation_atlas


class Memory(PartCropMemory):
    def __init__(self):
        self.name='puppet';self.policy={}
    def evidence(self,crop):
        k=int(crop[0,0,0]);return {'score':.8 if k==1 else .2,'crop_score':.6 if k==1 else .4,'parts':[.1,.2] if k==1 else [-.1,.3]}


def picture(k=1):return np.full((96,96,3),k,np.uint8)


class Matte:
    def predict(self,frame,**kw):
        mask=np.zeros(frame.shape[:2],np.float32);mask[24:72,26:70]=1
        return mask,{},None


def test_crop_calibration_and_alignment():
    memory=Memory();p=picture();n=picture(2);m=Matte().predict(p)[0]
    assert memory.query(p) is None
    assert memory.calibrate('puppet',[p]*3,[n]*3)['threshold']==.5
    result=memory.query_matte(p,m,(20,20,76,76));assert result['object']=='puppet' and result['recognition_crop']==[23,21,73,75]
    assert memory.query_matte(n,m,(20,20,76,76)) is None
    assert memory.query_matte(p,m,(0,0,24,24)) is None
    with pytest.raises(ValueError):memory.query_matte(p,m,(-1,0,96,96))
    with pytest.raises(ValueError):memory.calibrate('puppet',[p]*3,[p]*3)
    assert memory.query(p) is None


def test_guided_atlas_atomic_rejection(tmp_path):
    memory=Memory();p=picture();n=picture(2);memory.calibrate('puppet',[p]*3,[n]*3)
    # no mocked flow evidence is needed: unchanged constant frames have perfect agreement.
    proposal=(20,20,76,76);frames=[p]*6;proposals=[proposal]*6
    path=tmp_path/'atlas.png';path.write_bytes(b'old')
    with pytest.raises(ValueError,match='localization agreement'):
        export_isolation_atlas(frames,Matte(),memory=memory,object_name='puppet',output=path,proposals=[proposal]*5+[(0,0,24,24)])
    assert path.read_bytes()==b'old'
    with pytest.raises(ValueError,match='recognition or localization'):
        export_isolation_atlas([p]*5+[n],Matte(),memory=memory,object_name='puppet',output=path,proposals=proposals)
    assert path.read_bytes()==b'old'
    def cancel():raise RuntimeError('Cancelled')
    with pytest.raises(RuntimeError,match='Cancelled'):
        export_isolation_atlas(frames,Matte(),memory=memory,object_name='puppet',output=path,proposals=proposals,cancel=cancel)
    assert path.read_bytes()==b'old'
    report=export_isolation_atlas(frames,Matte(),memory=memory,object_name='puppet',output=path,proposals=proposals,edge_radius=0)
    assert report['frames']==6 and report['min_object_score']==.8 and path.read_bytes().startswith(b'\x89PNG')


def test_real_part_crop_evidence():
    import os
    from test_object_matte_v26 import picture as object_picture
    from studio_mv_object_memory import ObjectEncoder, CalibratedObjectMemory
    from studio_mv_object_matte import PatchObjectMatte
    from studio_mv_object_locator import PartLocator
    root=os.environ.get('SKELLYMOTION_OBJECT_MODELS')
    if not root:pytest.skip('Optional pinned model not configured')
    enc=ObjectEncoder(root);matte=PatchObjectMatte(enc);views=[object_picture(0),object_picture(4)]
    matte.fit(views);memory=CalibratedObjectMemory(enc);memory.enroll('puppet',[a for a,_ in views]);loc=PartLocator(matte,memory,'puppet')
    parts=[]
    for a,m in views:
        head=m.copy();head[81:]=0;body=m.copy();body[:81]=0;parts.append((a,head,body))
    assert min(loc.fit_parts(parts))>=8
    model=PartCropMemory(loc);r=model.evidence(object_picture(8)[0])
    assert len(r['parts'])==2 and np.isfinite([r['score'],r['crop_score'],*r['parts']]).all()
    assert model.query(object_picture(8)[0]) is None
