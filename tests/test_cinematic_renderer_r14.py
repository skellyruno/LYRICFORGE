"""Real native renderer protocol tests; Windows may explicitly lack a 3.3 driver."""
import os
from pathlib import Path
import shutil
import struct
import subprocess
import pytest
import numpy as np

ROOT=Path(__file__).resolve().parents[1]/'cinematic_scenes'
BACKEND=os.environ.get('SCENE_BACKEND')

@pytest.fixture(scope='module')
def backend():
    if not BACKEND:pytest.skip('Optional native renderer not built')
    return BACKEND

@pytest.fixture(scope='module')
def ready(backend):
    p=subprocess.run([backend,'--probe'],capture_output=True,timeout=30)
    if os.name=='nt' and p.returncode==78:
        assert b'SKELL_WGL_UNAVAILABLE' in p.stderr
        pytest.skip(p.stderr.decode(errors='replace').strip())
    assert p.returncode==0,p.stderr.decode(errors='replace')
    assert b'Renderer ' in p.stderr and b'GL ' in p.stderr
    return backend

def request(exe,shader,payload,n=3,w=320,h=180):
    return subprocess.run([exe,str(shader),str(w),str(h),str(n),'0'],input=payload,capture_output=True,timeout=90)

def payload():
    return struct.pack('=18f',0.,0.,0.,1.,1.,1.,1.,.5,1.,1.,1.,1.,2.,1.,2.,1.,1.,1.)

def test_invalid_clock_rejected(backend):
    p=request(backend,ROOT/'seal.frag',b'',n=0)
    assert p.returncode!=0 and b'Invalid renderer clock/dimensions' in p.stderr
    p=request(backend,ROOT/'seal.frag',b'',w=321)
    assert p.returncode!=0 and not p.stdout

@pytest.mark.parametrize('template',['chamber','lock','seal'])
def test_actual_native_pixels_and_frame_progress(ready,template,tmp_path):
    shader=tmp_path/'cinématique.frag'
    shutil.copyfile(ROOT/(template+'.frag'),shader)
    p=request(ready,shader,payload())
    assert p.returncode==0,p.stderr.decode(errors='replace')
    assert len(p.stdout)==3*320*180*3
    frames=np.frombuffer(p.stdout,dtype=np.uint8).reshape(3,180,320,3)
    assert frames.std()>4
    assert np.abs(frames[0].astype(float)-frames[-1]).mean()>1
    assert [x for x in p.stderr.splitlines() if x.startswith(b'SKELL_FRAME ')]==[b'SKELL_FRAME 1/3',b'SKELL_FRAME 2/3',b'SKELL_FRAME 3/3']

def test_bad_binary_payload_never_succeeds(ready):
    for data,reason in [(payload()[:-4],b'Truncated animation payload'),(payload()+b'x',b'Animation payload/output mismatch'),(struct.pack('=18f',float('nan'),*([1.]*17)),b'Nonfinite animation value')]:
        p=request(ready,ROOT/'seal.frag',data)
        assert p.returncode!=0 and reason in p.stderr

def test_progress_and_cancellation_through_ffmpeg(ready,tmp_path):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):pytest.skip('FFmpeg not installed')
    import studio_scene_kit as kit
    import studio_cinematic_tracks as tracks
    scene=dict(schema=2,template='seal',frames=12,fps=24,tracks={
        name:[dict(frame=0,value=lo if name in ('camera','angle','motion') else 1.,ease='smooth',locked=True),
              dict(frame=11,value=hi if name in ('camera','angle','motion') else 1.,ease='linear',locked=True)]
        for name,(lo,hi) in tracks.FIELDS.items()})
    seen=[];out=tmp_path/'done.mp4'
    kit.render(scene,out,backend=ready,width=640,height=360,progress=seen.append)
    assert out.stat().st_size>1000 and seen[-1]==12 and seen==sorted(set(seen))
    aborted=tmp_path/'aborted.mp4'
    def cancel():raise RuntimeError('Test cancellation')
    with pytest.raises(RuntimeError,match='Test cancellation'):
        kit.render(scene,aborted,backend=ready,width=640,height=360,cancel=cancel)
    assert not aborted.exists() and not list(tmp_path.glob('.scene-*'))

def test_stream_capability_probe(backend):
    p=subprocess.run([backend,'--stream-probe'],capture_output=True,timeout=10)
    assert p.returncode==0 and p.stdout.strip()==b'SKELL_STREAM_V1'


def test_stream_pixels_match_fixed_protocol(ready):
    shader=ROOT/'seal.frag';data=payload()
    fixed=request(ready,shader,data)
    streamed=subprocess.run([ready,str(shader),'320','180','3','stream-v1'],input=data,capture_output=True,timeout=90)
    assert streamed.returncode==fixed.returncode==0
    assert streamed.stdout==fixed.stdout and len(streamed.stdout)==3*320*180*3

def test_stage_capability_probe(backend):
    p=subprocess.run([backend,'--stage-probe'],capture_output=True,timeout=10)
    assert p.returncode==0 and p.stdout.strip()==b'SKELL_STAGE_V1'
