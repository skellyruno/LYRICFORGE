"""Independent bounded cinematic curves, compatible with the R11 scene clock.
No caller-supplied paths, shaders or expressions. Review never mutates the input.
"""
import bisect
import copy
import math
import struct

FIELDS = {'camera': (0, 2), 'angle': (0, 1), 'motion': (0, 2),
          'exposure': (.25, 2), 'light': (.1, 2), 'atmosphere': (0, 2)}
TEMPLATES = {'chamber', 'lock', 'seal'}
EASES = ('linear', 'smooth', 'hold', 'spline')


def number(v, lo, hi):
    return type(v) in (float, int) and math.isfinite(v) and lo <= v <= hi


def validate(scene):
    if not isinstance(scene, dict) or set(scene) != {'schema', 'template', 'frames', 'fps', 'tracks'}:
        raise ValueError('Invalid cinematic scene fields')
    n, fps, tracks = scene['frames'], scene['fps'], scene['tracks']
    if (type(scene['schema']) is not int or scene['schema'] != 2
            or not isinstance(scene['template'], str) or scene['template'] not in TEMPLATES
            or type(n) is not int or not 2 <= n <= 1800
            or type(fps) is not int or fps not in (24, 30)
            or not isinstance(tracks, dict) or set(tracks) != set(FIELDS)):
        raise ValueError('Invalid cinematic scene clock or tracks')
    for name, keys in tracks.items():
        if not isinstance(keys, list) or not 2 <= len(keys) <= 64:
            raise ValueError('Invalid key count: ' + name)
        previous = -1
        for key in keys:
            if (not isinstance(key, dict) or set(key) != {'frame', 'value', 'ease', 'locked'}
                    or type(key['frame']) is not int or not previous < key['frame'] < n
                    or not number(key['value'], *FIELDS[name]) or key['ease'] not in EASES
                    or type(key['locked']) is not bool):
                raise ValueError('Invalid track key: ' + name)
            previous = key['frame']
        if keys[0]['frame'] != 0 or previous != n - 1:
            raise ValueError('Track must cover entire scene: ' + name)
    return scene


def from_legacy(scene):
    """Lossless conversion of R11's shared key times; original easing is retained."""
    if not isinstance(scene, dict) or scene.get('schema') != 1:
        raise ValueError('Expected a legacy scene')
    out = {k: scene[k] for k in ('template', 'frames', 'fps')}
    out.update(schema=2, tracks={name: [dict(frame=k['frame'], value=k[name], ease=k['ease'],
                                             locked=i in (0, len(scene['keys'])-1))
                                       for i, k in enumerate(scene['keys'])] for name in FIELDS})
    return validate(out)


def _tangent(keys, i):
    # Weighted harmonic mean of neighboring secants: monotonic, no overshoot.
    if i == 0 or i == len(keys)-1 or keys[i-1]['ease'] != 'spline' or keys[i]['ease'] != 'spline':
        return 0.0
    a, b, c = keys[i-1:i+2]
    h, j = b['frame']-a['frame'], c['frame']-b['frame']
    d, e = (b['value']-a['value'])/h, (c['value']-b['value'])/j
    if d*e <= 0:
        return 0.0
    return (3*(h+j))/((2*j+h)/d+(j+2*h)/e)


def _sample(keys, frame):
    i = bisect.bisect_right([k['frame'] for k in keys], frame)-1
    a = keys[i]
    if i == len(keys)-1 or a['ease'] == 'hold':
        return float(a['value'])
    b = keys[i+1]; h = b['frame']-a['frame']; t = (frame-a['frame'])/h
    if a['ease'] == 'spline':
        t2, t3 = t*t, t*t*t
        v = ((2*t3-3*t2+1)*a['value'] + (t3-2*t2+t)*h*_tangent(keys, i)
             + (-2*t3+3*t2)*b['value'] + (t3-t2)*h*_tangent(keys, i+1))
        return min(max(v, min(a['value'], b['value'])), max(a['value'], b['value']))
    if a['ease'] == 'smooth':
        t = t*t*(3-2*t)
    return float(a['value']+(b['value']-a['value'])*t)


def sample(scene, frame):
    validate(scene)
    if type(frame) is not int or not 0 <= frame < scene['frames']:
        raise ValueError('Frame outside scene')
    return tuple(_sample(scene['tracks'][name], frame) for name in FIELDS)


def samples(scene):
    validate(scene)
    return [tuple(_sample(scene['tracks'][name], i) for name in FIELDS)
            for i in range(scene['frames'])]


def renderer_payload(scene):
    """Six native float32 values per frame, in existing R11 renderer order."""
    return b''.join(struct.pack('=6f', *row) for row in samples(scene))


def retime(scene, cues, *, channels=('motion',), timeline_start=0, radius=6):
    """Globally select legal onsets per requested track; never move locked/hold keys.
    Cue positions are measured on the 30 fps Sequence clock. Other tracks are untouched.
    """
    validate(scene)
    if (not isinstance(channels, (tuple, list)) or not channels or len(channels) > len(FIELDS)
            or any(not isinstance(k, str) or k not in FIELDS for k in channels)
            or len(set(channels)) != len(channels) or type(timeline_start) is not int
            or not 0 <= timeline_start <= 54000 or type(radius) is not int or not 0 <= radius <= 12
            or not isinstance(cues, list) or len(cues) > 720):
        raise ValueError('Invalid choreography request')
    n, fps = scene['frames'], scene['fps']; weights = {}
    for c in cues:
        if (not isinstance(c, dict) or set(c) != {'frame', 'strength'} or type(c['frame']) is not int
                or not 0 <= c['frame'] <= 54000 or not number(c['strength'], 0, 1)):
            raise ValueError('Invalid soundtrack cue')
        f = round((c['frame']-timeline_start)*fps/30)
        if 0 < f < n-1:
            weights[f] = max(weights.get(f, 0), c['strength'])
    out = copy.deepcopy(scene); report = []
    for name in channels:
        keys = scene['tracks'][name]; times = [k['frame'] for k in keys]
        fixed = {i for i, k in enumerate(keys) if i in (0, len(keys)-1) or k['locked']
                 or k['ease'] == 'hold' or (i and keys[i-1]['ease'] == 'hold')}
        table = {0: (0., ())}
        for i in range(1, len(keys)):
            t = times[i]; options = {t}
            if i not in fixed:
                options.update(f for f in weights if abs(f-t) <= radius
                               and not any(min(f,t) <= times[j] <= max(f,t) for j in fixed))
            gap = min(max(1, fps//6), t-times[i-1]); new = {}
            for f in sorted(options):
                choices = [(score + (weights.get(f,0)-.08*abs(f-t) if i not in fixed else 0), path+(f,))
                           for prev, (score,path) in table.items() if f-prev >= gap]
                if choices:
                    new[f] = max(choices, key=lambda v: (v[0], tuple(-abs(x-y) for x,y in zip(v[1],times[1:]))))
            table = new
        if n-1 not in table:
            raise ValueError('No legal choreography proposal')
        for i, f in enumerate(table[n-1][1], 1):
            out['tracks'][name][i]['frame'] = f
            report.append(dict(channel=name, original_frame=times[i], suggested_frame=f,
                               locked=i in fixed, strength=weights.get(f, 0)))
    validate(out)
    return {'scene': out, 'suggestions': report, 'notice': 'Review only; original scene unchanged.'}
