"""Review-first selection and reference provenance for the production board."""


def reference_status(shot, take, assets, refs):
    """ComfyUI binds all ordered references; other sources remain advisory."""
    record = assets.get(take['asset'], {}).get('comfy_take')
    if record is None:
        return 'not_recorded'
    assigned = shot['references']
    if record.get('shot') != shot['id'] or record.get('references') != assigned:
        return 'mismatch'
    versions = (record.get('settings') or {}).get('reference_versions')
    if any(k not in refs for k in assigned):
        return 'mismatch'
    if versions is None:
        return 'legacy' if assigned else 'matched'
    return 'matched' if versions == [refs[k]['version'] for k in assigned] else 'mismatch'


def suggestions(direction):
    return [[r['shot'], r['take']] for r in direction['shots'] if r['status'] == 'suggested']


def accept_suggestions(shots, direction, requested):
    """Return the exact reviewed proposal, without changing any selection."""
    if (not isinstance(requested, list) or not 1 <= len(requested) <= 1000
            or any(not isinstance(p, list) or len(p) != 2 or any(type(i) is not int for i in p) for p in requested)):
        raise ValueError('Choose reviewed take suggestions')
    expected = suggestions(direction)
    if requested != expected:
        raise ValueError('Take recommendations changed; reload and review again')
    by_id = {s['id']: s for s in shots}
    for shot_id, take_id in expected:
        s = by_id.get(shot_id)
        if s is None or s['selected'] is not None or not any(t['id'] == take_id for t in s['takes']):
            raise ValueError('Take recommendations changed; reload and review again')
    return expected
