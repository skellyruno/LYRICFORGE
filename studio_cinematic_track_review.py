"""Review one scene against the audible part of an existing music layer."""
import studio_cinematic_tracks as tracks
from studio_cinematic_cues import analyze


def review(state, assets, scene, music_layer, at, channels, radius, detector=analyze):
    if isinstance(scene, dict) and scene.get('schema') == 1:
        scene = tracks.from_legacy(scene)
    tracks.validate(scene)
    if type(at) is not int or not 0 <= at <= 54000:
        raise ValueError('Invalid scene start')
    end = at + (scene['frames']*30 + scene['fps']-1)//scene['fps']
    if end > state['base']['frames']:
        raise ValueError('Scene exceeds sequence range')
    layers = [x for x in state['layers'] if x['id'] == music_layer
              and x['kind'] in ('music', 'stem') and x['gain'] > 0]
    if len(layers) != 1:
        raise ValueError('Choose a non-muted music layer')
    x = layers[0]
    lo, hi = max(at, x['at']), min(end, x['at']+x['length'])
    if hi <= lo:
        raise ValueError('Music does not overlap scene')
    cues = detector(assets[x['asset']]['path'], (x['offset']+lo-x['at'])/30, (hi-lo)/30)
    cues = [{'frame': c['frame']+lo, 'strength': c['strength']} for c in cues
            if type(c['frame']) is int and 0 <= c['frame'] < hi-lo]
    result = tracks.retime(scene, cues, channels=channels, timeline_start=at, radius=radius)
    return {**result, 'cue_count': len(cues), 'clock_fps': 30, 'analysis_range': [lo, hi]}
