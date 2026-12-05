import subprocess
import numpy as np
import pytest
from studio_scratch_pcm import checked_pcm, covered_frames


def test_camera_terminal_shortfall_never_padded():
    rate=11025;expected=rate*75
    raw=np.ones(expected-1024,dtype='<f4').tobytes()
    with pytest.raises(ValueError,match='decoded'):
        checked_pcm(raw,expected,rate)
    x=checked_pcm(raw,expected,rate,terminal_camera=True)
    assert len(x)==expected-1024 and np.all(x==1)
    assert covered_frames(x,rate)==2247


def test_camera_strict_invalid_and_large_shortfall():
    rate=11025;expected=rate*8
    for raw in (b'',b'bad',np.ones(expected-rate//2,dtype='<f4').tobytes(),np.full(expected,np.nan,dtype='<f4').tobytes()):
        with pytest.raises(ValueError):
            checked_pcm(raw,expected,rate,terminal_camera=True)
    x=checked_pcm(np.ones(expected-50,dtype='<f4').tobytes(),expected,rate)
    assert len(x)==expected and not x[-50:].any()


def test_real_aac_decoder_tail(tmp_path):
    path=tmp_path/'scratch.m4a';rate=11025;expected=rate*8
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'sine=f=230:r={rate}:d=8','-c:a','aac',str(path)],check=True)
    raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-ac','1','-ar',str(rate),'-f','f32le','-'])
    x=checked_pcm(raw,expected,rate,terminal_camera=True)
    assert expected-round(rate*.125)<=len(x)<=expected
    assert np.std(x)>.01 and covered_frames(x,rate)<=240
