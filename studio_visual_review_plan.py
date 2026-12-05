"""Allocate decoded visual QA samples to visible, unmodified picture intervals."""

PICTURE = {'visual', 'title', 'tracked', 'editorial', 'participant'}


def visible_ranges(lo, hi, occupied):
    spans = [(lo, hi)] if hi > lo else []
    for a, b in sorted(occupied):
        spans = [(x, y) for l, r in spans for x, y in ((l, min(r, a)), (max(l, b), r)) if x < y]
    return spans


def sample_points(spans):
    count = sum(b-a for a, b in spans)
    if not count:
        return []
    def at(index):
        for a, b in spans:
            if index < b-a:
                return a+index
            index -= b-a
        raise ValueError('Invalid visible sample index')
    return list(dict.fromkeys((at(count//3), at(2*count//3))))


def plan(state, budget=12):
    if type(budget) is not int or not 1 <= budget <= 24:
        raise ValueError('Invalid visual review budget')
    # Match renderer ordering: participant layers are behind other overlays.
    layers = sorted((x for x in state['layers'] if x['kind'] in PICTURE),
                    key=lambda x: x['kind'] != 'participant')
    def interval(x):
        return x['at'], x['at']+x['length']
    transitions = [(t['at']-t['half'], t['at']+t['half']) for t in state['transitions']]
    rows = []
    cursor = 0
    for i, piece in enumerate(state['base'].get('pieces', [])):
        n = piece['length']
        if piece['asset'] != 'source':
            spans = visible_ranges(cursor+1, cursor+n-1, transitions+[interval(x) for x in layers])
            rows.append({'id': f'base-cut-{i+1}', 'asset': piece['asset'], 'at': cursor,
                         'offset': piece['start'], 'candidates': sample_points(spans), 'points': []})
        cursor += n
    unsupported = {'cinematic': 0, 'participant': 0, 'other': 0}
    for i, x in enumerate(layers):
        if x['kind'] != 'visual' or 'camera' in x or 'effects' in x:
            key = 'participant' if x['kind']=='participant' else 'cinematic' if x['kind'] in ('visual','title') else 'other'
            unsupported[key] += 1
            continue
        lo=x['at']+x.get('fade_in',x.get('fade',0))+1
        hi=x['at']+x['length']-x.get('fade_out',x.get('fade',0))-1
        spans=visible_ranges(lo,hi,transitions+[interval(y) for y in layers[i+1:]])
        rows.append({'id': x['id'], 'asset': x['asset'], 'at': x['at'], 'offset': x['offset'],
                     'candidates': sample_points(spans), 'points': []})
    # First sample every eligible picture range before spending a second sample.
    for index in range(2):
        for row in rows:
            if budget and len(row['candidates']) > index:
                row['points'].append(row['candidates'][index]);budget -= 1
    for row in rows:
        row.pop('candidates')
    return rows, unsupported
