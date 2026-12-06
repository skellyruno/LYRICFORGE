import copy
import pytest
from studio_mv_live_editorial import config,validate


def fixture():
    x=dict(id='effect',kind='editorial',at=12,length=24,mode='ghost',delay_frames=5,shift=-.2,opacity=.55,pulse=True,region=[.2,.2,.4,.6])
    s=dict(base={'pieces':[{'length':60},{'length':60}]},layers=[x],transitions=[])
    return s,x


def test_editorial_config_and_clock():
    s,x=fixture();before=copy.deepcopy(s);validate(s,x);assert s==before
    assert config(x)==dict(mode='ghost',delay_frames=5,shift=-.2,opacity=.55,pulse=True,refine_matte=True,region=[.2,.2,.4,.6])
    assert config(dict(mode='collage',delay_frames=8))==dict(mode='collage',delay_frames=8)


@pytest.mark.parametrize('change',[dict(at=50),dict(length=7),dict(length=301),dict(shift=float('nan')),dict(region=[.9,.1,.3,.3]),dict(pulse=1),dict(opacity=0),dict(delay_frames=17)])
def test_editorial_rejects_bad_geometry(change):
    s,x=fixture();x.update(change)
    with pytest.raises(ValueError):validate(s,x)


@pytest.mark.parametrize('kind',['visual','tracked','participant','editorial'])
def test_editorial_overlap_rejected(kind):
    s,x=fixture();s['layers'].append(dict(id='other',kind=kind,at=20,length=10))
    with pytest.raises(ValueError,match='overlap'):validate(s,x)
    s['layers'][-1]['at']=36;validate(s,x)


def test_transition_and_audio():
    s,x=fixture();s['layers'].append(dict(id='music',kind='music',at=0,length=60));validate(s,x)
    s['transitions']=[dict(at=36,half=3)]
    with pytest.raises(ValueError,match='transition'):validate(s,x)
