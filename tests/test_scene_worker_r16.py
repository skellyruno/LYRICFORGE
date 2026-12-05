import os
from pathlib import Path
import struct
import subprocess
import time
import pytest
import studio_scene_preview as p
import studio_scene_worker as worker
import studio_scene_kit as kit
from test_scene_preview_r15 import scene

BACKEND=os.environ.get('SCENE_BACKEND')
pytestmark=pytest.mark.skipif(not BACKEND,reason='Native scene renderer exercised in dedicated cinematic CI')

@pytest.fixture(autouse=True)
def cleanup():
    worker.shutdown();p._render.cache_clear()
    yield
    worker.shutdown();p._render.cache_clear()

def test_stream_protocol_and_pixel_parity():
    shader=kit.ROOT/'lock.frag';s=scene('lock');payloads=[struct.pack('=6f',*kit.sample(s,f)) for f in (0,5,11,23)]
    cmd=[BACKEND,str(shader),'320','180',str(len(payloads))]
    expected=subprocess.check_output([*cmd,'0'],input=b''.join(payloads),stderr=subprocess.DEVNULL)
    actual=subprocess.check_output([*cmd,'stream-v1'],input=b''.join(payloads),stderr=subprocess.DEVNULL)
    assert actual==expected
    # EOF between requests is legal; partial frames remain invalid.
    assert subprocess.check_output([BACKEND,str(shader),'320','180','8','stream-v1'],input=payloads[0],stderr=subprocess.DEVNULL)==expected[:320*180*3]
    bad=subprocess.run([*cmd,'stream-v1'],input=payloads[0]+b'x',capture_output=True)
    assert bad.returncode!=0 and b'Truncated animation payload' in bad.stderr

def test_reuse_and_switch():
    s=scene('lock');p.preview(s,0,'fast',backend=BACKEND);first=worker._worker;pid=first.proc.pid
    for f in (2,5,11,23):p.preview(s,f,'fast',backend=BACKEND)
    assert worker._worker.proc.pid==pid and worker._worker.count==5
    p.preview(s,11,'detail',backend=BACKEND)
    assert first.proc.poll() is not None and worker._worker is not first
    second=worker._worker;p.preview(scene('seal'),11,'detail',backend=BACKEND)
    assert second.proc.poll() is not None

def test_dead_process_recovered():
    s=scene();p.preview(s,0,'fast',backend=BACKEND);first=worker._worker
    first.proc.kill();first.proc.wait();p.preview(s,1,'fast',backend=BACKEND)
    assert worker._worker is not first and worker._worker.count==1

def test_idle_retirement(monkeypatch):
    monkeypatch.setattr(worker,'IDLE_SECONDS',.15)
    p.preview(scene(),0,'fast',backend=BACKEND);first=worker._worker
    deadline=time.monotonic()+3
    while worker._worker is not None and time.monotonic()<deadline:time.sleep(.02)
    assert worker._worker is None and first.proc.poll() is not None

def test_request_budget_retires(monkeypatch):
    monkeypatch.setattr(worker,'LIMIT',3)
    s=scene()
    for f in (0,1):p.preview(s,f,'fast',backend=BACKEND)
    first=worker._worker;p.preview(s,2,'fast',backend=BACKEND)
    assert worker._worker is None and first.proc.poll() is not None
    p.preview(s,3,'fast',backend=BACKEND);assert worker._worker.count==1

def test_timeout_kills_worker(monkeypatch,tmp_path):
    if os.name=='nt':pytest.skip('POSIX fixture executable')
    exe=tmp_path/'hung';exe.write_text('#!/usr/bin/env python3\nimport sys,time\nif sys.argv[1]=="--stream-probe":print("SKELL_STREAM_V1")\nelse:time.sleep(60)\n');exe.chmod(0o755)
    monkeypatch.setattr(worker,'TIMEOUT',.15)
    with pytest.raises(RuntimeError,match='timed out'):p.preview(scene(),0,'fast',backend=exe)
    assert worker._worker is None

def test_legacy_renderer(monkeypatch):
    # Force the compatibility path on a known native executable.
    monkeypatch.setattr(worker,'supports_stream',lambda _:False)
    r=p.preview(scene(),0,'fast',backend=BACKEND)
    assert r['png'].startswith(b'\x89PNG') and worker._worker is None
