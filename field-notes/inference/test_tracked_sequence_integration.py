"""Actual saved sequence export and reference frame checks."""
import subprocess
from pathlib import Path
import numpy as np
import cv2
import pytest
import studio_sequence as seq
import studio_sequence_render as renderer
import studio_tracked_graphic as tracked
from test_tracked_graphic import footage


def test_sequence_export(tmp_path):
    raw=tmp_path/'raw.mp4';footage(raw)
    source=tmp_path/'source.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(raw),'-f','lavfi','-i','sine=frequency=220:sample_rate=48000:duration=3','-vf','tpad=stop_mode=clone:stop_duration=1','-c:v','libx264','-pix_fmt','yuv420p','-r','30','-c:a','aac','-t','3','-threads','2',str(source)],check=True)
    assets={'source':dict(path=source,duration=3.,has_video=True,has_audio=True)}
    store=seq.Store(tmp_path,assets)
    x=dict(id='track-1',kind='tracked',at=6,length=45,region=[.16,.20,.58,.56],style='outline',aspect='landscape',mode='perspective',text='SKELL MOTION')
    store.mutate(0,{'op':'put','layer':x});state=store.snapshot(1)
    assert state['layers'][0]['text']=='SKELL MOTION'
    assert tracked.preview_source(state,6)==('source',6)
    assert tracked.preview_frame(state,assets,6,640,360).startswith(b'\xff\xd8')
    store.mutate(1,{'op':'undo'});assert not store.snapshot(2)['layers']
    store.mutate(2,{'op':'redo'});state=store.snapshot(3)
    with pytest.raises(ValueError,match='tracking anchor'):seq.apply(state,{'op':'ripple','instruction':'cut 0 to 1'},assets)
    out=tmp_path/'output.mp4';result=renderer.render(state,assets,out,width=640,height=360)
    assert result['review']['frames']==90 and result['review']['av_delta_ms']<=1
    assert result['tracking'][0]['frames']==45
    base=tmp_path/'untracked.mp4';renderer.render(seq.initial(assets),assets,base,width=640,height=360)
    a=cv2.VideoCapture(str(base));b=cv2.VideoCapture(str(out));diffs=[]
    try:
        for i in range(90):
            ok,f=a.read();ok2,g=b.read();assert ok and ok2
            diffs.append(np.abs(f.astype(float)-g.astype(float)).mean())
    finally:a.release();b.release()
    assert np.mean(diffs[6:51])>np.mean(diffs[:6])+1
    assert np.mean(diffs[6:51])>np.mean(diffs[51:])+1
