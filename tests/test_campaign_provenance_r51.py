import copy
import hashlib
import pytest
from studio_campaign_provenance import recoverable


def fixture():
    task = {'shot': 4, 'campaign_key': 'key', 'template': 'local',
            'template_sha256': 'a'*64, 'frames': 90, 'native_frames': 72,
            'width': 640, 'height': 360, 'seed': 42, 'prompt': 'Slow camera',
            'references': ['room', 'hero'], 'reference_versions': ['r', 'h']}
    hashes = ['b'*64, 'c'*64]
    settings = {k: copy.deepcopy(task[k]) for k in ('campaign_key','template','template_sha256',
                'frames','native_frames','width','height','seed','reference_versions')}
    settings.update(prompt_sha256=hashlib.sha256(task['prompt'].encode()).hexdigest(), reference_sha256=hashes)
    asset = {'has_video': True, 'comfy_take': {'shot':4, 'references':['room','hero'], 'settings':settings}}
    return task, asset, hashes


def test_exact_current_provenance_and_legacy():
    task, asset, hashes = fixture()
    assert recoverable(asset, task) and recoverable(asset, task, hashes)
    assert not recoverable(asset, task, hashes[::-1])
    before = copy.deepcopy(asset)
    for key in asset['comfy_take']['settings']:
        broken = copy.deepcopy(asset)
        broken['comfy_take']['settings'].pop(key)
        assert not recoverable(broken, task), key
    assert asset == before


@pytest.mark.parametrize('key,value', [('reference_sha256',['invalid','c'*64]),
    ('reference_sha256',['b'*64]), ('reference_versions',['h','r']), ('native_frames',73),
    ('template_sha256','d'*64), ('prompt_sha256','f'*64)])
def test_reject_mismatched_or_malformed_records(key,value):
    task, asset, _ = fixture()
    asset['comfy_take']['settings'][key] = value
    assert not recoverable(asset, task)
