import subprocess
import numpy as np
import pytest
from PIL import Image
import studio_production_review as qc

def test_phrase_repetitions_and_missing():
    words=[dict(text='Skell',start=0,end=.2),dict(text='Motion',start=.2,end=.4),dict(text='Skell',start=1,end=1.2),dict(text='Motion',start=1.2,end=1.5)]
    assert qc.phrase_cues(words,'SKELL motion!',nth=2,edge='end',fps=60)==90
    assert qc.phrase_cues(words,'Skell Motion',offset=-8)==0
    with pytest.raises(ValueError): qc.phrase_cues(words,'Skell Motion',nth=3)
    with pytest.raises(ValueError): qc.phrase_cues(list(reversed(words)),'Motion')

def test_picture_review_chunk_boundary():
    x=np.zeros((300,16,32,3),np.uint8);x[:16]=120;x[24:]=120;x[256:]=200
    r=qc.picture_metrics(x)
    assert [2.,3.] in r['black_ranges']
    assert 32.0 in r['cut_candidates']
    assert [3.,32.] in r['still_ranges']
    assert not qc.picture_metrics(np.full((1,16,32,3),100,np.uint8))['still_ranges']

def test_real_review(tmp_path):
    movie=tmp_path/'moving.mp4'; sheet=tmp_path/'sheet.png'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24:duration=2','-f','lavfi','-i','sine=frequency=400:sample_rate=48000:duration=2','-c:v','libx264','-threads','1','-c:a','aac','-shortest',str(movie)],check=True,timeout=30)
    r=qc.review(movie,sheet)
    assert r['audio_present'] and r['mono_rms_dbfs']>-30 and not r['errors'] and not r['black_ranges']
    assert len(r['sheet_times'])==8
    with Image.open(sheet) as im: assert im.size==(1280,404)
    with pytest.raises(FileExistsError): qc.review(movie,sheet)


@pytest.mark.parametrize('fps',[1,8,24,30])
def test_exact_three_second_freeze(fps):
    x=np.full((3*fps,16,32,3),100,np.uint8)
    assert qc.picture_metrics(x,fps)['still_ranges']==[[0.,3.]]
    assert not qc.picture_metrics(x,fps,duration=2.99)['still_ranges']


def test_sampled_ranges_do_not_exceed_media_clock():
    x=np.zeros((8,16,32,3),np.uint8)
    assert qc.picture_metrics(x,duration=.91)['black_ranges']==[[0.,.91]]
    assert not qc.picture_metrics(x[:4],duration=.49)['black_ranges']
    assert qc.picture_metrics(x[:4],duration=1.)['black_ranges']==[[0.,.5]]
    for d in (0,-1,float('inf'),float('nan'),True):
        with pytest.raises(ValueError):qc.picture_metrics(x,duration=d)
