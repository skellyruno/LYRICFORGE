import subprocess
import numpy as np
import pytest
import studio_cinematic_effects as fx


def keys(g,c):
    return [dict(frame=f,glow=g if f>=15 else 0.,chromatic=c if f>=15 else 0.) for f in (0,14,15,29)]


def decode(graph,label):
    raw=subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=30:d=1','-filter_complex_threads','1','-filter_complex',graph,'-map',f'[{label}]','-pix_fmt','rgb24','-fps_mode','passthrough','-f','rawvideo','-threads','1','-'],timeout=30)
    return np.frombuffer(raw,dtype=np.uint8).reshape(-1,180,320,3)


@pytest.mark.parametrize('g,c',[(.30,0.),(0.,.12),(.30,.12)])
def test_actual_picture_effects(g,c):
    k=keys(g,c);a,parts,b=fx.graph(k,0,30,320,180,0,30)
    original=decode('[0:v]format=gbrp,format=yuva420p[out]','out')
    changed=decode(';'.join([f'[0:v]null[{a}]',*parts]),b)
    assert changed.shape==original.shape==(30,180,320,3)
    assert np.array_equal(original[:15],changed[:15])
    assert np.abs(changed[15:].astype(float)-original[15:]).mean()>.2
    assert np.array_equal(changed,decode(';'.join([f'[0:v]null[{a}]',*parts]),b))


def test_source_clock_trim_and_bounds():
    k=keys(.3,.12)
    assert fx.sample(k,15)==(.3,.12)
    assert fx.graph(k,0,15,320,180,0,30) is None
    _,p,_=fx.graph(k,15,15,320,180,0,30)
    assert 'all_opacity 0.300' in p[0] and 'rh 3' in p[0] and 'bh -3' in p[0]
    for bad in ([dict(frame=0,glow=float('nan'),chromatic=0),k[-1]], [k[-1],k[0]], [dict(frame=0,glow=.4,chromatic=0),k[-1]], [dict(frame=0,glow=0,chromatic=0,expression='bad'),k[-1]]):
        with pytest.raises(ValueError):fx.validate(bad,30)
    with pytest.raises(ValueError):fx.graph(k,15,16,320,180,0,30)
