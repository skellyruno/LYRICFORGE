import cv2 as cv
import numpy as np
import pytest
from studio_mv_dynamic_isolation import dynamic_masks
from studio_mv_isolation_atlas import export_dynamic_atlas
from studio_mv_object_locator import PartLocator
from studio_mv_part_crop_memory import PartCropMemory

class FixtureMemory(PartCropMemory):
    def __init__(self):self.name='puppet';self.policy={'puppet':{'threshold':.5}}
    def evidence(self,crop):
        # Blue object = accepted, green impostor = rejected. Test fixture only.
        hit=np.count_nonzero((crop[:,:,0]>200)&(crop[:,:,1]<50))>64
        return {'score':.8 if hit else .1,'crop_score':.6 if hit else .2,'parts':[.1,.2] if hit else [-.1,.2]}

class FixtureMatte:
    def predict(self,crop,*,require_complete):
        mask=((crop[:,:,0]>200)&(crop[:,:,1]<50) | (crop[:,:,1]>200)&(crop[:,:,0]<50)).astype(np.float32)
        if require_complete and (mask[:2].any() or mask[-2:].any() or mask[:,:2].any() or mask[:,-2:].any()):raise ValueError('Object touches selected crop boundary')
        return mask,{},None

def sequence(n=8):
    rng=np.random.default_rng(35);bg=rng.integers(80,130,(120,160,3),np.uint8);out=[];boxes=[]
    for j in range(n):
        f=bg.copy();x=45+j;f[30:90,x:x+40]=[240,20,20];out.append(f);boxes.append((x-4,26,x+44,94))
    return out,boxes

class Locator:
    name='puppet';policy={'threshold':.5}
    def __init__(self,boxes,miss=(),ambiguous=()):self.boxes=boxes;self.miss=miss;self.ambiguous=ambiguous;self.i=0
    def query_detail(self,frame):
        i=self.i;self.i+=1
        if i in self.ambiguous:return None,'ambiguous'
        if i in self.miss:return None,'missing'
        return {'object':self.name,'box':self.boxes[i],'score':.8},'detected'

def test_bracketed_dynamic_atlas(tmp_path):
    frames,boxes=sequence();memory=FixtureMemory();matte=FixtureMatte();path=tmp_path/'out.png'
    rows=export_dynamic_atlas(frames,Locator(boxes,(3,4)),matte,memory=memory,object_name='puppet',output=path,temporal=True)
    assert rows['detected_frames']==6 and rows['bracketed_frames']==2 and rows['min_bracket_agreement']>=.75
    im=cv.imread(str(path),cv.IMREAD_UNCHANGED);assert im.shape[2]==4
    w,h=rows['tile_size'];c=rows['columns'];first=im[:h,:w,3];last=im[(7//c)*h:(7//c+1)*h,(7%c)*w:(7%c+1)*w,3]
    assert np.where(last>=128)[1].mean()>np.where(first>=128)[1].mean()+5
    before=path.read_bytes()
    for locator,pattern in [(Locator(boxes,(0,)),'first and last'),(Locator(boxes,(2,3,4,5)),'gap exceeds'),(Locator(boxes,ambiguous=(3,)),'ambiguous')]:
        with pytest.raises(ValueError,match=pattern):export_dynamic_atlas(frames,locator,matte,memory=memory,object_name='puppet',output=path)
        assert path.read_bytes()==before
    def cancel():raise RuntimeError('Cancelled')
    with pytest.raises(RuntimeError,match='Cancelled'):export_dynamic_atlas(frames,Locator(boxes),matte,memory=memory,object_name='puppet',output=path,cancel=cancel)
    assert path.read_bytes()==before

def test_recovered_frame_requires_fresh_recognition(tmp_path):
    frames,boxes=sequence();frames[3]=frames[3].copy();x=48;frames[3][30:90,x:x+40]=[20,240,20];memory=FixtureMemory()
    # A color/identity change cannot be authorized by transport alone. Either
    # bidirectional photo evidence or the fresh crop identity must reject it.
    out=tmp_path/'out.png';out.write_bytes(b'old')
    with pytest.raises(ValueError,match='flow unreliable|endpoints disagree|recognition rejected|disagrees'):
        export_dynamic_atlas(frames,Locator(boxes,(3,)),FixtureMatte(),memory=memory,object_name='puppet',output=out)
    assert out.read_bytes()==b'old'

def test_dynamic_cut_and_source_bounds():
    frames,boxes=sequence();frames[4][:]=255
    with pytest.raises(ValueError,match='shot cut'):dynamic_masks(frames,Locator(boxes),FixtureMatte(),memory=FixtureMemory(),object_name='puppet')
    frames,boxes=sequence();frames[0][:90,45:85]=[240,20,20];boxes[0]=(41,0,89,94)
    with pytest.raises(ValueError,match='crop boundary'):dynamic_masks(frames,Locator(boxes),FixtureMatte(),memory=FixtureMemory(),object_name='puppet')

def test_locator_distinguishes_ambiguity():
    loc=PartLocator.__new__(PartLocator);loc.name='puppet';loc.policy={'threshold':.5};loc.candidates=lambda image:[{'box':(10,10,60,60),'score':.8},{'box':(70,70,100,100),'score':.7}]
    assert loc.query_detail(None)==(None,'ambiguous') and loc.query(None) is None
    loc.candidates=lambda image:[];assert loc.query_detail(None)==(None,'missing')
    loc.policy=None;assert loc.query_detail(None)==(None,'uncalibrated')
