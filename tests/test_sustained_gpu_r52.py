"""Explicit physical-GPU production gate; never count CPU fallback as a pass."""
import json
import os
from pathlib import Path
import subprocess
import time
import pytest
import studio_sequence as seq
import studio_sequence_render as renderer
import studio_sequence_deep_review as deep
import studio_cinematic_captions as captions
import studio_performance as perf


@pytest.mark.skipif(os.getenv('SKELL_REQUIRE_UHD_GPU')!='1',reason='Explicit physical GPU and 4K workload required')
def test_sustained_uhd_production(tmp_path):
    encoders=perf.available_gpu_encoders()
    assert encoders,'No working hardware H.264 encoder; physical-GPU proof not established'
    duration=120;frames=duration*30;w,h=3840,2160
    source=tmp_path/'source.mp4';other=tmp_path/'take.mp4';out=tmp_path/'uhd.mp4'
    def ff(*args):
        subprocess.run(['ffmpeg','-v','error','-nostdin',*map(str,args)],check=True,timeout=300)
    ff('-f','lavfi','-i',f'testsrc2=s=640x360:r=30:d={duration}',
       '-f','lavfi','-i',f'sine=f=440:r=48000:d={duration}','-c:v','libx264',
       '-preset','ultrafast','-threads','2','-c:a','aac',source)
    ff('-f','lavfi','-i','testsrc2=s=640x360:r=30:d=6','-vf','hflip',
       '-c:v','libx264','-threads','2',other)
    a={'source':{'path':source,'duration':float(duration),'has_video':True,'has_audio':True},
       'take':{'path':other,'duration':6.,'has_video':True,'has_audio':False}}
    state=seq.apply(seq.initial(a),{'op':'assemble-picture','edits':[
        {'asset':'take','at':1800,'length':180,'offset':0}]},a)
    ass=captions.build([{'start':110.,'end':111.,'text':'Final'},
                        {'start':111.,'end':112.,'text':'shot'}],frames,w,h,'word-highlight')
    start=time.monotonic()
    result=renderer.render(state,a,out,width=w,height=h,caption_ass=ass,encoder='gpu')
    seconds=time.monotonic()-start
    assert result['encoder'] in encoders and not result['fallback'],result
    assert result['review']['frames']==frames and result['review']['presentation_clock_verified']
    review=deep.review(out,frames)
    assert review['decoded_frames']==frames and review['integrated_lufs'] is not None
    report={'encoder':result['encoder'],'seconds':round(seconds,3),'render_fps':round(frames/seconds,3),
            'frames':frames,'width':w,'height':h,'bytes':out.stat().st_size,'clock':result['review'],
            'decode':review,'scope':'Actual sequence with a cutaway and late caption; final H.264 encode on GPU, other stages may use CPU.'}
    proof=Path(os.getenv('SCENE_PROOF_DIR','scene-proof'));proof.mkdir(parents=True,exist_ok=True)
    (proof/'r52-sustained-uhd-gpu.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
