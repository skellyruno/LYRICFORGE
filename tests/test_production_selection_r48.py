import copy
import pytest
from studio_production_selection import reference_status, suggestions, accept_suggestions


def test_ordered_reference_evidence_and_legacy():
    shot = {'id': 1, 'references': ['room', 'hero']}
    take = {'asset': 'generated'}
    refs = {'hero': {'version': 'h'}, 'room': {'version': 'r'}}
    record = {'shot': 1, 'references': ['room', 'hero'], 'settings': {'reference_versions': ['r', 'h']}}
    assets = {'generated': {'comfy_take': record}}
    assert reference_status(shot, take, assets, refs) == 'matched'
    record['settings']['reference_versions'] = ['h', 'r']
    assert reference_status(shot, take, assets, refs) == 'mismatch'
    record['settings'].clear()
    assert reference_status(shot, take, assets, refs) == 'legacy'
    record['references'].reverse()
    assert reference_status(shot, take, assets, refs) == 'mismatch'
    record['references'].reverse();record['shot'] = 2
    assert reference_status(shot, take, assets, refs) == 'mismatch'
    assert reference_status(shot, take, {}, refs) == 'not_recorded'


def test_accept_exact_proposal_without_overwriting_owner():
    shots = [{'id': 1, 'selected': 3, 'takes': [{'id': 3}]},
             {'id': 2, 'selected': None, 'takes': [{'id': 1}, {'id': 2}]},
             {'id': 3, 'selected': None, 'takes': [{'id': 4}]}]
    direction = {'shots': [{'shot': 1, 'status': 'selected', 'take': 3},
                           {'shot': 2, 'status': 'suggested', 'take': 2},
                           {'shot': 3, 'status': 'protected', 'take': None}]}
    before = copy.deepcopy(shots)
    assert suggestions(direction) == [[2, 2]]
    assert accept_suggestions(shots, direction, [[2, 2]]) == [[2, 2]]
    for bad in ([], [[2, 1]], [[1, 3], [2, 2]], [[2, True]], [[2, 2], [2, 2]]):
        with pytest.raises(ValueError):
            accept_suggestions(shots, direction, bad)
    assert shots == before
    shots[1]['selected'] = 1
    with pytest.raises(ValueError, match='changed'):
        accept_suggestions(shots, direction, [[2, 2]])
