import subprocess
import numpy as np
import pytest
import studio_cinematic_captions as c

WORDS=[{'start':.5,'end':1.,'text':'Original'},{'start':1.,'end':1.5,'text':'motion'},{'start':1.5,'end':2.,'text':'test'}]

def test_clock_and_safe_text():
    rows=c.words_on_clock([{'start':0,'end':.5,'text':r'{\pos(0,0)}'},{'start':.4,'end':1,'text':'safe'}],30)
    assert rows[0]['end']==12 and rows[1]['start']==12
    assert '{' not in rows[0]['text'] and '\\' not in rows[0]['text']
    text=c.build(WORDS,90,640,360,'word-highlight')
    assert text.count('Dialogue:')==3 and '0:00:00.50,0:00:01.00' in text
    assert c.build(WORDS,90,640,360,'subtitles').count('Dialogue:')==1
    for bad in ([{'start':0,'end':float('nan'),'text':'x'}],[{'start':2.,'end':4.,'text':'x'}],[{'start':0,'end':1,'text':'x\nfoo'}],[]):
        with pytest.raises(ValueError):c.build(bad,90,640,360,'subtitles')


def test_real_libass_pixels(tmp_path):
    (tmp_path/'captions.ass').write_text(c.build(WORDS,90,640,360,'word-highlight'),encoding='utf-8')
    args=['ffmpeg','-v','error','-f','lavfi','-i','color=c=0x101913:s=640x360:r=30:d=3','-vf','ass=captions.ass','-pix_fmt','rgb24','-f','rawvideo','-threads','1','-']
    x=np.frombuffer(subprocess.check_output(args,cwd=tmp_path,timeout=30),dtype=np.uint8).reshape(90,360,640,3)
    assert np.array_equal(x[0],x[14]) and np.array_equal(x[0],x[60])
    assert np.abs(x[15].astype(float)-x[0]).sum()>10000
    assert np.abs(x[30].astype(float)-x[15]).sum()>10000
    assert np.array_equal(x[15],x[29])
    assert not np.any(x[15,:180]!=x[0,:180])
