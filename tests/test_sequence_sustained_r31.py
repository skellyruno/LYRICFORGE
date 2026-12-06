"""Multi-minute actual render, including cuts, overlays and late captions."""
import os
from pathlib import Path
import subprocess
import time
import numpy as np
import studio_sequence as seq
import studio_sequence_render as renderer
import studio_sequence_deep_review as deep
import studio_cinematic_captions as captions
import studio_performance as perf


def test_sustained_three_minute_render(tmp_path):
    duration=180;frames=duration*30
    source=tmp_path/'source.mp4';alt=tmp_path/'alternate.mp4';out=tmp_path/'sustained.mp4'
    def ff(*args):return subprocess.check_output(['ffmpeg','-v','error','-nostdin','-y',*map(str,args)],timeout=120)
    ff('-f','lavfi','-i',f'color=red:s=160x90:r=30:d={duration}','-f','lavfi','-i',f'sine=f=440:r=48000:d={duration}','-c:v','libx264','-preset','ultrafast','-threads','1','-c:a','aac',source)
    ff('-f','lavfi','-i','color=blue:s=160x90:r=30:d=60','-c:v','libx264','-preset','ultrafast','-threads','1',alt)
    a={'source':{'path':source,'duration':float(duration),'has_video':True,'has_audio':True},'alt':{'path':alt,'duration':60.,'has_video':True,'has_audio':False}}
    state=seq.initial(a)
    state=seq.apply(state,{'op':'assemble-picture','edits':[{'asset':'alt','at':1800,'length':1800,'offset':0}]},a)
    assert state['base']['frames']==frames
    words=[{'start':175.,'end':176.,'text':'Final'},{'start':176.,'end':177.,'text':'shot'}]
    ass=captions.build(words,frames,160,90,'word-highlight')
    started=time.monotonic()
    result=renderer.render(state,a,out,width=160,height=90,caption_ass=ass,encoder='gpu')
    assert result['review']['frames']==frames and result['review']['presentation_clock_verified']
    if not perf.available_gpu_encoders():assert result['encoder']=='libx264' and result['fallback']
    report=deep.review(out,frames)
    assert report['decoded_frames']==frames and report['integrated_lufs'] is not None
    def pixel(t):
        return np.frombuffer(ff('-ss',str(t),'-i',out,'-frames:v','1','-an','-pix_fmt','rgb24','-f','rawvideo','-threads','1','-'),np.uint8).reshape(90,160,3)
    assert pixel(15)[20,80,0]>220 and pixel(90)[20,80,2]>220 and pixel(150)[20,80,0]>220
    assert not np.array_equal(pixel(174),pixel(175.5))
    print(f'Sustained test {frames} frames in {time.monotonic()-started:.2f}s; encoder {result["encoder"]}')
    proof=Path(os.getenv('SCENE_PROOF_DIR','scene-proof'));proof.mkdir(parents=True,exist_ok=True)
    import shutil
    shutil.copyfile(out,proof/'r31-sustained-180s-fixture.mp4')
