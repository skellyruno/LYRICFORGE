import numpy as np
import pytest
import studio_cinematic_music as m


def fixture(step=False):
    t=.2;starts=[];end=48
    while t<end-.1:
        starts.append(t)
        bpm=(90 if t<24 else 150) if step else 82+70*t/end
        t+=60/bpm
    x=np.zeros((end+4)*16000,dtype=np.float32);u=np.arange(800)/16000
    for i,t in enumerate(starts):
        p=round(t*16000);x[p:p+800]+=(.8 if i%4==0 else .5)*np.sin(2*np.pi*95*u)*np.exp(-60*u)
    return x,np.array(starts)


@pytest.mark.parametrize('step',[False,True])
def test_adaptive_real_pcm(step):
    x,starts=fixture(step);_,flux=m.features(x);r=m.rhythm(flux)
    assert r['tempo_mode']=='adaptive' and len(r['beats'])==len(starts)
    assert np.max(np.abs(np.asarray(r['beats'])/30-starts))<.05
    assert max(r['beats'])<48*30 and r==m.rhythm(flux)
    assert max(z['bpm'] for z in r['tempo_segments'])/min(z['bpm'] for z in r['tempo_segments'])>1.3


def test_stable_subdivisions_and_noise_keep_original():
    rng=np.random.default_rng(7)
    x=rng.normal(0,.05,32*16000).astype(np.float32);_,f=m.features(x)
    assert m.rhythm(f)==m.fixed_rhythm(f)
    u=np.arange(800)/16000;x=np.zeros(48*16000,dtype=np.float32)
    for i,t in enumerate(np.arange(.2,47.9,.25)):
        p=round(t*16000);x[p:p+800]+=(.8 if i%2==0 else .3)*np.sin(2*np.pi*95*u)*np.exp(-60*u)
    _,f=m.features(x);assert m.rhythm(f)==m.fixed_rhythm(f)
