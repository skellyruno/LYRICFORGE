import hashlib,json,struct
import numpy as np
import pytest
from studio_mv_avatar import verify_glb,composite_avatar


def test_static_asset_pin_and_external_rejection(tmp_path):
    p=tmp_path/'test.glb'
    def write(doc):
        j=json.dumps(doc).encode();j+=b' '*((-len(j))%4);raw=struct.pack('<4sIII4s',b'glTF',2,20+len(j),len(j),b'JSON')+j;p.write_bytes(raw);return hashlib.sha256(raw).hexdigest()
    base={'asset':{'version':'2.0'},'meshes':[{}]}
    sha=write(base);assert verify_glb(p,sha)['meshes']==1
    with pytest.raises(ValueError,match='checksum'):verify_glb(p,'0'*64)
    sha=write({**base,'images':[{'uri':'outside.png'}]})
    with pytest.raises(ValueError,match='self-contained'):verify_glb(p,sha)
    sha=write({**base,'animations':[{}]})
    with pytest.raises(ValueError,match='does not support'):verify_glb(p,sha)


def test_premultiplied_placement_and_bounds():
    bg=np.full((100,160,3),50,np.uint8);a=np.zeros((40,40,4),np.uint8);a[:,:,:3]=255;a[10:30,10:30,:3]=(0,0,200);a[10:30,10:30,3]=255
    out=composite_avatar(bg,a,(.5,.5),.4)
    assert np.array_equal(out[50,80],[0,0,200]) and np.array_equal(out[30,60],bg[30,60])
    assert np.array_equal(composite_avatar(bg,a,(.5,.5),.4,0),bg)
    assert composite_avatar(bg,a,(.5,.5),.4,bottom_fade=.2)[58,80,2]<out[58,80,2]
    with pytest.raises(ValueError,match='clip'):composite_avatar(bg,a,(0,.5),.4)
