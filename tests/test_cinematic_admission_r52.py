import copy
import numpy as np
import pytest
from studio_comfy_graph import validate_output_graph
from studio_appearance_samples import SampleEncoder, temporal


REQUIRED = {'$SKELL_TEXT', '$SKELL_SEED', '$SKELL_FRAMES', '$SKELL_REFERENCE_1'}


def graph():
    return {'1': {'inputs': {'text': '$SKELL_TEXT', 'seed': '$SKELL_SEED', 'frames': '$SKELL_FRAMES'}},
            '2': {'inputs': {'image': '$SKELL_REFERENCE_1'}},
            '3': {'inputs': {'source': ['1', 0], 'ref': ['2', 0]}},
            '4': {'inputs': {'video': ['3', 0]}}}


def test_output_dependency_proof():
    g = graph(); before = copy.deepcopy(g)
    assert validate_output_graph(g, '4', REQUIRED) == {'reachable_nodes': 4, 'total_nodes': 4}
    assert g == before
    del g['3']['inputs']['ref']
    with pytest.raises(ValueError, match='upstream'):
        validate_output_graph(g, '4', REQUIRED)


@pytest.mark.parametrize('value,message', [(['4', 0], 'cycle'), (['9', 0], 'missing'), (['2', -1], 'socket')])
def test_invalid_reachable_graph(value, message):
    g = graph(); g['3']['inputs']['ref'] = value
    with pytest.raises(ValueError, match=message):
        validate_output_graph(g, '4', REQUIRED)


def test_exact_sample_reuse_and_temporal_evidence():
    calls = []
    def encode(frame):
        calls.append(frame.copy()); return [1., 0.] if frame[0, 0, 0] == 0 else [0., 1.]
    a = np.zeros((24, 32, 3), np.uint8); b = a.copy(); b[0, 0, 0] = 255
    e = SampleEncoder(encode)
    v = [e(a), e(a.copy()), e(b)]
    assert len(calls) == 2 and e.statistics() == {'requested': 3, 'encoded': 2, 'reused': 1}
    assert temporal(v) == {'adjacent_cosine': [1., 0.], 'minimum': 0.}
    assert temporal([e(a)] * 3)['minimum'] == 1.


def test_bad_embedding_rejected():
    a = np.zeros((24, 32, 3), np.uint8)
    for v in ([0., 0.], [float('nan'), 1.], [[1., 0.]]):
        with pytest.raises(ValueError):
            SampleEncoder(lambda _: v)(a)
