import json
import math
import os
import subprocess
from pathlib import Path
import pytest
import numpy as np
import studio_sentinel as sentinel
import studio_scene_kit as kit
import studio_scene_assets as registry


def scene(shot='approach',frames=30):
    return dict(schema=4,template='sentinel',fps=30,frames=frames,shot=shot)


def test_strict_contract_and_continuity():
    for shot in sentinel.SHOTS:
        s=scene(shot);assert kit.validate(s)==s
        assert len(sentinel.payload(s))==30*109*4
        assert all(math.isfinite(x) for x in sentinel.values(s,0))
        assert sentinel.payload(s)==sentinel.payload(s)
    for a,b in zip(sentinel.SHOTS,sentinel.SHOTS[1:]):
        left=sentinel.values(scene(a),29);right=sentinel.values(scene(b),0)
        assert np.allclose(left[13:77],right[13:77])
        assert np.allclose(left[77:],right[77:])
        assert left[:3]!=right[:3]  # deliberate camera cut
    for patch in ({'shot':'unknown'},{'frames':181},{'frames':True},{'fps':24},{'template':'../bad'},{'shader':'bad'}):
        with pytest.raises(ValueError):kit.validate({**scene(),**patch})
    assert kit.scene_id(scene(),640,360)!=kit.scene_id(scene('release'),640,360)
    with pytest.raises(ValueError):kit.sample(scene(),0)


def test_native_character_and_registry(tmp_path):
    backend=os.environ.get('SCENE_BACKEND')
    if not backend:pytest.skip('Native backend not configured')
    s=scene('recognition');out=tmp_path/'sentinel.mp4'
    kit.render(s,out,backend=backend,width=640,height=360)
    def frame(t):
        return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-ss',str(t),'-i',str(out),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-threads','1','-']),np.uint8).reshape(360,640,3)
    a,b=frame(0),frame(.85)
    assert a.std()>8 and np.abs(a.astype(float)-b).mean()>1
    ident=registry.publish(tmp_path,s,out,640,360)
    assert registry.assets(tmp_path)[ident]['scene_settings']==s
    with pytest.raises(FileExistsError):kit.render(s,out,backend=backend,width=640,height=360)
    with pytest.raises(ValueError):kit.render(s,tmp_path/'bad.mp4',backend=backend,width=640,height=360,stage_payload=sentinel.payload(s))
