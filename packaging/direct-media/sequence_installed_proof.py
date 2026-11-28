"""Exercise the installed multitrack renderer, without requiring any AI models."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import studio_sequence as seq
import studio_sequence_documentary as documentary
import studio_sequence_render as renderer


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def run(fixtures, output):
    fixtures, output = Path(fixtures).resolve(), Path(output).resolve()
    video, music = fixtures / 'video.mp4', fixtures / 'pcm24.wav'
    sources = {str(p): digest(p) for p in (video, music)}
    assets = {
        'source': {'path': video, 'duration': 8., 'has_video': True, 'has_audio': True},
        'cutaway': {'path': video, 'duration': 8., 'has_video': True, 'has_audio': True},
        'music': {'path': music, 'duration': 8., 'has_video': False, 'has_audio': True, 'music': True},
    }
    state = seq.initial(assets)
    for action in (
        {'op': 'put', 'layer': {'id': 'picture', 'kind': 'visual', 'asset': 'cutaway', 'at': 60, 'length': 60, 'offset': 90, 'fade': 4}},
        {'op': 'put', 'layer': {'id': 'score', 'kind': 'music', 'asset': 'music', 'at': 0, 'length': 210, 'gain': .12, 'duck': True}},
        {'op': 'put', 'layer': {'id': 'impact', 'kind': 'sfx', 'effect': 'impact', 'at': 150, 'length': 20, 'gain': .08}},
        {'op': 'ripple', 'instruction': 'cut 1 to 2'},
        {'op': 'transition', 'kind': 'dip', 'at': 30, 'half': 5},
    ):
        state = seq.apply(state, action, assets)
    if state['base']['frames'] != 210 or len(state['layers']) < 3:
        raise RuntimeError('Unexpected ripple sequence')
    with tempfile.TemporaryDirectory(prefix='installed-sequence-') as folder:
        target = Path(folder) / 'render.mp4'
        stats = renderer.render(state, assets, target, width=320, height=180)
        info = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,duration,nb_frames,avg_frame_rate', '-of', 'json', str(target)], timeout=30))
        streams = {row['codec_type']: row for row in info['streams']}
        if set(streams) != {'audio', 'video'} or any(abs(float(x['duration']) - 7.) > .001 for x in streams.values()) or int(streams['video']['nb_frames']) != 210:
            raise RuntimeError('Installed sequence clock mismatch: ' + repr(streams))
        subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-i', str(target), '-f', 'null', '-'], check=True, timeout=60)
    # Installed executable must import reviewed footage, reject out-of-range edits,
    # generate real cue-matched suggestions and publish a verified full render.
    with tempfile.TemporaryDirectory(prefix='installed-documentary-') as folder:
        root=Path(folder)
        clip=root/'motion.mp4'
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=s=320x180:r=30:d=5','-c:v','libx264','-threads','1',str(clip)],check=True,timeout=60)
        credit={'title':'Test instrument','creator':'Generated QA fixture','license':'owned','source_url':'','keywords':['instrument','detector'],'start':1.,'end':5.,'confirmed':True,'context':'Generated QA fixture, not archival footage'}
        with clip.open('rb') as stream:
            rec=documentary.import_clip(root,stream,clip.name,credit,lambda p:{'duration':5.,'has_video':True})
        project={'source':assets['source'],**documentary.assets(root)}
        original=seq.initial(project)
        proposal=documentary.propose(original,project,[{'text':'instrument','start':2.,'end':2.3},{'text':'detector','start':2.3,'end':2.5}],'cinematic')
        if not proposal['suggestions']:raise RuntimeError('Installed reviewed footage proposal absent: '+repr(proposal))
        edited=seq.apply(original,proposal['suggestions'][0]['action'],project);layer=edited['layers'][0]
        assert edited['base']==original['base'] and layer['offset']>=30 and layer['offset']+layer['length']<=150
        try:seq.apply(edited,{'op':'put','layer':{**layer,'offset':0}},project)
        except ValueError:pass
        else:raise RuntimeError('Installed approved range bypass')
        documentary_report=documentary.credits(edited,project)
        assert documentary_report['footage'][0]['source_sha256']==digest(clip)
        doc_target=root/'documentary.mp4'
        doc_stats=renderer.render(edited,project,doc_target,width=320,height=180)
        subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(doc_target),'-f','null','-'],check=True,timeout=60)
        assert doc_stats['review']['frames']==240
    if any(digest(Path(path)) != value for path, value in sources.items()):
        raise RuntimeError('Source media changed')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({'passed': True, 'frames': 210, 'seconds': 7., 'layer_count': len(state['layers']), 'streams': streams, 'render': stats, 'sources_preserved': True, 'documentary_passed': True, 'documentary_render': doc_stats, 'documentary_credits': documentary_report}, indent=2), encoding='utf-8')
