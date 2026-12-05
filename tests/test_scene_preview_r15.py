import io
import os
from pathlib import Path
import struct
import subprocess
import time
import numpy as np
import pytest
from PIL import Image
import studio_scene_preview as p
import studio_scene_kit as kit
import studio_cinematic_tracks as tracks


def scene(template='lock',frames=24):
    return dict(schema=2,template=template,frames=frames,fps=24,tracks={
        k:[dict(frame=0,value=lo if k in ('camera','angle','motion') else 1.,ease='smooth',locked=True),
           dict(frame=frames-1,value=hi if k in ('camera','angle','motion') else 1.,ease='linear',locked=True)]
        for k,(lo,hi) in tracks.FIELDS.items()})


@pytest.fixture(scope='module')
def backend():
    backend=os.environ.get('SCENE_BACKEND')
    if not backend:pytest.skip('Native scene renderer exercised in dedicated cinematic CI')
    return backend


@pytest.mark.parametrize('template',['chamber','lock','seal'])
def test_preview_matches_native_frame_exactly(template,backend):
    s=scene(template);f=11
    r=p.preview(s,f,'fast',backend=backend)
    raw=subprocess.check_output([backend,str(kit.ROOT/(template+'.frag')),'320','180','1','0'],input=struct.pack('=6f',*kit.sample(s,f)),stderr=subprocess.DEVNULL)
    pixels=np.asarray(Image.open(io.BytesIO(r['png'])))
    assert pixels.shape==(180,320,3) and pixels.std()>4
    assert pixels.tobytes()==raw
    assert p.preview(s,f,'fast',backend=backend)['cached']
    assert p.preview(s,23,'fast',backend=backend)['png']!=r['png']


def test_preview_quality_and_bounds(backend):
    s=scene();r=p.preview(s,0,'detail',backend=backend)
    assert Image.open(io.BytesIO(r['png'])).size==(640,360)
    for f in (-1,24,True):
        with pytest.raises(ValueError):p.preview(s,f,'fast',backend=backend)
    with pytest.raises(ValueError):p.preview(s,0,'2160p',backend=backend)
    with pytest.raises(ValueError):p.preview({'template':'../secret'},0,'fast',backend=backend)


def test_busy_does_not_start_renderer(backend):
    assert p._GATE.acquire(blocking=False)
    try:
        with pytest.raises(RuntimeError,match='busy'):p.preview(scene(),0,'fast',backend=backend)
    finally:p._GATE.release()


def test_cache_invalidates_on_different_values(backend):
    s=scene();r=p.preview(s,11,'fast',backend=backend)
    s['tracks']['exposure'][0]['value']=.25;s['tracks']['exposure'][-1]['value']=.25
    changed=p.preview(s,11,'fast',backend=backend)
    assert not changed['cached'] and changed['png']!=r['png']
    assert p.preview(s,11,'fast',backend=backend)['cached']
    assert p._render.cache_info().currsize<=32
