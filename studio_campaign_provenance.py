"""Immutable campaign provenance: verified inputs, not a visual identity claim."""
import hashlib
import re


HASH = re.compile(r'[0-9a-f]{64}')


def recoverable(asset, task, reference_sha256=None):
    """Require complete metadata and optionally the freshly decoded input hashes.

    The caller must also verify the registered media digest and presentation clock.
    Legacy records stay available for manual review, never automatic recovery.
    """
    take = asset.get('comfy_take') or {}
    settings = take.get('settings') or {}
    expected = {k: task[k] for k in ('campaign_key', 'template', 'template_sha256',
                'frames', 'native_frames', 'width', 'height', 'seed', 'reference_versions')}
    expected['prompt_sha256'] = hashlib.sha256(task['prompt'].encode()).hexdigest()
    hashes = settings.get('reference_sha256')
    return (asset.get('has_video') is True and take.get('shot') == task['shot']
            and take.get('references') == task['references']
            and all(k in settings and settings[k] == v for k, v in expected.items())
            and isinstance(hashes, list) and len(hashes) == len(task['references'])
            and all(isinstance(h, str) and HASH.fullmatch(h) for h in hashes)
            and (reference_sha256 is None or hashes == reference_sha256))
