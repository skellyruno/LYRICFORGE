import subprocess
import numpy as np
import pytest
import studio_mv_lyrics as l
import studio_mv as mv
import studio_mv_direction as d
import studio_mv_performance as performance


def test_authored_timing_and_markers():
    rows=l.parse('[offset:100]\n[00:00.10]white *red* {\\pos(0,0)}\n[00:01.00]\n[00:02.00]no emphasis',150)
    assert [(r['start'],r['end']) for r in rows]==[(6,33),(63,150)]
    assert r'{\c&H4E4BE9&}red{\c&HFFFFFF&}' in rows[0]['text']
    assert r'\pos' not in rows[0]['text']
    for text in ['[00:00]unmatched *word','[00:00]**','[00:00]'+('x'*113),'[00:00]','[01:00]late']:
        with pytest.raises(ValueError):l.parse(text,150)
    assert l.parse('[00:00]hold\n[00:10]next',360)[0]['end']==120


def test_actual_graph_caption_pixels_and_audio(tmp_path):
    from pathlib import Path
    song=tmp_path/'song.m4a';video=tmp_path/'source.mp4';out=tmp_path/'actual.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=4','-c:a','aac',str(song)],check=True)
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=0x202530:s=640x360:r=30:d=4','-c:v','libx264','-threads','1',str(video)],check=True)
    rows=l.parse('[00:00.50]white *red*\n[00:02.00]\n[00:03.00]white',120)
    (tmp_path/'lyrics.ass').write_text(l.build(rows,640,360),encoding='utf-8')
    profile=d.resolve('original');cuts=[dict(start=0.,end=4.,strong=False,flash=False)]
    seg,passes=performance.synchronized_segments(cuts,{'path':video,'duration':4.})
    args,graph,_=mv.build_mv_render(song,seg,passes,640,360,30,out,['-c:v','libx264','-threads','1','-crf','16'],duration=4,script_name='graph.txt',direction=profile,audio_copy=True,lyric_ass_name='lyrics.ass')
    (tmp_path/'graph.txt').write_text(graph);args[1:1]=['-filter_complex_threads','1'];subprocess.run(args,cwd=tmp_path,check=True,capture_output=True,timeout=60)
    frames=np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',str(out),'-f','rawvideo','-pix_fmt','rgb24','-threads','1','-']),np.uint8).reshape(-1,360,640,3)
    assert len(frames)==120
    def red(f):
        a=f.astype(int);return (a[:,:,0]>a[:,:,1]+55)&(a[:,:,0]>a[:,:,2]+55)
    assert red(frames[30]).sum()>10 and not red(frames[5]).any() and not red(frames[80]).any() and not red(frames[105]).any()
    assert (frames[105].min(axis=2)>170).sum()>10
    def payload(p):return subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-map','0:a','-c','copy','-f','adts','-'])
    assert payload(song)==payload(out)
