"""Opt-in live participant layers on the saved 30 fps sequence clock.
Only unambiguous original footage intervals; foreground tracked labels may overlap.
Artwork is project-scoped, content-addressed and versioned like other sequence assets.
"""
import copy
import math
from pathlib import Path
import re
from studio_mv_sequence_assets import folder, fingerprint

PREFIX = 'participant-'
PNG = re.compile(r'[a-f0-9]{64}\.png')


def artworks(root):
    p = folder(root)
    if not p.exists(): return {}
    out = {}
    for a in sorted(p.glob('*.png'))[:64]:
        if not PNG.fullmatch(a.name) or a.is_symlink(): continue
        try:
            size, sha = fingerprint(a)
            if size > 8 * 1024 * 1024 or sha != a.stem: continue
            out[PREFIX + a.stem] = dict(path=a, has_video=False, has_audio=False,
                                        music=False, keywords=[], duration=0., participant_artwork=True,
                                        sha256=sha)
        except (OSError, ValueError): continue
    return out


def clock(scene):
    """No rounding drift: explicit 30fps source in, whole 24->30 frame conversion."""
    if not isinstance(scene, dict): raise ValueError('Invalid live scene')
    n, start = scene.get('frames'), scene.get('start')
    if type(n) is not int or not 8 <= n <= 288 or n % 4:
        raise ValueError('Live participant needs 8–288 shot frames, divisible by four')
    c,r=scene.get('columns',1),scene.get('rows',1)
    if type(c) is not int or type(r) is not int or not 1<=c<=12 or not 1<=r<=12:raise ValueError('Invalid atlas grid')
    if c*r>1 and n>120:raise ValueError('Animated atlas supports at most 120 frames')
    if type(start) not in (float, int) or not math.isfinite(start) or start < 0 or start > 86400:
        raise ValueError('Invalid live source start')
    source_frame = round(start * 30)
    if abs(start * 30 - source_frame) > 1e-5:
        raise ValueError('Live source start must align to the 30 fps timeline clock')
    return source_frame, n * 5 // 4


def config(layer):
    scene = layer.get('scene')
    if not isinstance(scene, dict) or not isinstance(scene.get('asset'), str) or not PNG.fullmatch(scene['asset']):
        raise ValueError('Choose a project participant artwork')
    clock(scene)
    return {'asset': PREFIX + scene['asset'][:-4], 'scene': copy.deepcopy(scene)}


def validate(state, layer, assets):
    from studio_mv_scene_editor import validate as validate_scene
    cfg = config(layer); scene = cfg['scene']; key = cfg['asset']
    a = assets.get(key)
    if layer.get('asset') != key or not a or not a.get('participant_artwork'):
        raise ValueError('Live participant artwork is missing or changed')
    p = Path(a['path'])
    if p.name != scene['asset']: raise ValueError('Live participant artwork mismatch')
    validate_scene(scene, p.parent, assets['source']['duration'])
    start, length = clock(scene); at = layer['at']
    if layer['length'] != length: raise ValueError('Live participant length must match the animation clock')
    cursor = 0; fits = False
    for piece in state['base']['pieces']:
        end = cursor + piece['length']
        if cursor <= at and at + length <= end:
            fits = piece['asset'] == 'source' and piece['start'] + at - cursor == start
            break
        cursor = end
    if not fits: raise ValueError('Live participant must match one intact original source interval')
    if any(x['id'] != layer['id'] and (x['kind'] in ('visual','participant') or (x['kind']=='tracked' and x.get('style') not in ('title','outline','target'))) and x['at'] < at+length and at < x['at']+x['length'] for x in state['layers']):
        raise ValueError('Live participant cannot overlap picture or tracking layers')
    if any(t['at']-t['half'] < at+length and at < t['at']+t['half'] for t in state['transitions']):
        raise ValueError('Live participant cannot overlap a picture transition')
    return scene


def render(base, layer, assets, output, width, height, *, cancel=lambda: None, depth_factory=None):
    """Fresh depth and tracking against the actual edited base, no audio replacement."""
    from studio_mv_scene_render import render_recipe
    from studio_mv_sprite_atlas import atlas_frames
    import tempfile
    if width * 9 != height * 16: raise ValueError('Live participant currently requires landscape 16:9')
    scene = layer['scene']; n = layer['length']; _, expected = clock(scene)
    if n != expected: raise ValueError('Live participant render clock mismatch')
    art = Path(assets[layer['asset']]['path']); output = Path(output)
    cfg = dict(mode='participant',asset=str(art),motion=[[0,scene['x'],scene['y'],scene['height']],[n-1,scene['end_x'],scene['end_y'],scene['height']]],depth_anchor=[scene['anchor_x'],scene['anchor_y']],light=scene['light'],shadow=scene['shadow'],contact_lock=bool(scene.get('contact',0)),exposure_match=bool(scene.get('exposure',0)),ambient_relight=scene.get('exposure',0)==2)
    if scene.get('camera',0): cfg['static_surface' if scene['camera']==2 else 'track_region']=[scene[k] for k in ('track_x','track_y','track_w','track_h')]
    with tempfile.TemporaryDirectory(prefix='.live-participant-',dir=output.parent) as temp:
        if scene.get('columns',1)*scene.get('rows',1)>1:
            sprites,reg=atlas_frames(cfg.pop('asset'),scene['columns'],scene['rows'],scene['frames'],folder=temp,cancel=cancel)
            # Deterministic nearest previous source tick; no fake interpolated motion.
            cfg.update(sprites=[sprites[j*4//5] for j in range(n)],registration=reg)
        recipe=dict(fps=30,frames=n,size=[width,height],sources={'base':str(base)},performance=[0,n,'base',layer['at']],layers={'base':cfg})
        report=render_recipe(recipe,output,cancel=cancel,depth_factory=depth_factory)
    if report['frames']!=n: raise RuntimeError('Live participant incomplete render')
    return report
