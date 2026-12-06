from types import SimpleNamespace
import subprocess
import pytest
from studio_cycles_device import device_policy,DEVICE_SCRIPT
from studio_mp4_layout import faststart


def configure(prefs,backend):
    scope={};exec(DEVICE_SCRIPT,scope);return scope['configure_gpu'](prefs,backend)


def test_device_default_and_preview():
    assert device_policy('720p','CPU')=='CPU'
    assert device_policy('1080p','optix')=='OPTIX'
    assert device_policy('preview','CUDA')=='CPU'
    with pytest.raises(ValueError):device_policy('720p','unknown')


def test_explicit_device_selection_never_enables_cpu():
    cpu=SimpleNamespace(type='CPU',name='CPU',use=True)
    cuda=SimpleNamespace(type='CUDA',name='GPU',use=False)
    other=SimpleNamespace(type='OPTIX',name='Other',use=True)
    prefs=SimpleNamespace(compute_device_type='',devices=[cpu,cuda,other],get_devices=lambda:None)
    assert configure(prefs,'CUDA')==['GPU']
    assert cuda.use and not cpu.use and not other.use
    with pytest.raises(RuntimeError,match='No matching'):configure(prefs,'HIP')
    assert not any(x.use for x in prefs.devices)


def test_actual_faststart_atom_order(tmp_path):
    a=tmp_path/'old.mp4';b=tmp_path/'new.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=160x90:r=30:d=0.8','-c:v','libx264','-threads','1',str(a)],check=True)
    subprocess.run(['ffmpeg','-v','error','-i',str(a),'-c','copy','-movflags','+faststart',str(b)],check=True)
    assert not faststart(a) and faststart(b)
    p=tmp_path/'broken.mp4';p.write_bytes(b'\x00\x00\x00\xffmoov')
    assert not faststart(p)
