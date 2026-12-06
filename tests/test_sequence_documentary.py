import io,json,shutil,subprocess
import pytest
import studio_sequence_documentary as doc
import studio_sequence as seq

def meta(**changes):
    return dict(title='Record stylus',creator='Example',license='owned',source_url='',keywords=['record','stylus'],start=1.,end=5.,confirmed=True,context='Illustrative recording technology')|changes

def test_validation_and_atomic_upload(tmp_path):
    def probe(p):return {'duration':6.,'has_video':True}
    for data in (meta(confirmed=False),meta(license='unknown'),meta(license='Pexels License',source_url='http://example.com'),meta(end=.5)):
        with pytest.raises(ValueError):doc.import_clip(tmp_path,io.BytesIO(b'video'),'clip.mp4',data,probe)
    with pytest.raises(ValueError):doc.import_clip(tmp_path,io.BytesIO(b'video'),'clip.mp4',meta(end=9.),probe)
    r=doc.import_clip(tmp_path,io.BytesIO(b'video'),'clip.mp4',meta(),probe);a=doc.assets(tmp_path)[r['id']]
    assert a['approved_range']==[30,150] and not a['has_audio']
    assert a['path'].read_bytes()==b'video'
    a['path'].write_bytes(b'other');assert not doc.assets(tmp_path)

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg required')
def test_real_reviewed_footage_selection_and_render(tmp_path):
    from studio_sequence_render import render
    def ff(*args):subprocess.run(['ffmpeg','-v','error','-y',*map(str,args)],check=True)
    source=tmp_path/'source.mp4';clip=tmp_path/'clip.mp4'
    ff('-f','lavfi','-i','testsrc2=s=160x90:r=30:d=12','-f','lavfi','-i','sine=f=440:r=48000:d=12','-c:v','libx264','-threads','1','-c:a','aac',source)
    ff('-f','lavfi','-i','testsrc2=s=160x90:r=30:d=6','-c:v','libx264','-threads','1',clip)
    with clip.open('rb') as f:r=doc.import_clip(tmp_path,f,'clip.mp4',meta(),lambda p:{'has_video':True,'duration':6.})
    a={'source':{'path':source,'duration':12.,'has_video':True,'has_audio':True},**doc.assets(tmp_path)};s=seq.initial(a)
    words=[{'text':'record','start':3.,'end':3.3},{'text':'stylus','start':3.3,'end':3.6}]
    result=doc.propose(s,a,words,'cinematic');assert result['suggestions'],result
    candidate=seq.apply(s,result['suggestions'][0]['action'],a);layer=candidate['layers'][0]
    assert layer['offset']>=30 and layer['offset']+layer['length']<=150 and candidate['base']==s['base']
    with pytest.raises(ValueError):seq.apply(candidate,{'op':'put','layer':{**layer,'offset':0}},a)
    report=doc.credits(candidate,a);assert report['footage'][0]['source_start_frame']==layer['offset']
    target=tmp_path/'result.mp4';render(candidate,a,target,width=160,height=90)
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(target)]))
    assert all(float(x['duration'])==12. for x in info['streams'])
