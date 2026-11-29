import copy
import json
import subprocess
import cv2 as cv
import numpy as np
import pytest
from studio_mv_scene_render import render_recipe


def test_scene_recipe_atomic_and_audio(tmp_path):
    source=tmp_path/'source.mp4';art=tmp_path/'art.png';target=tmp_path/'scene.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=160x120:rate=24:duration=2','-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=2','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(source)],check=True,timeout=30)
    image=np.zeros((40,80,4),np.uint8);image[4:-4,4:-4]=(20,240,20,255);assert cv.imwrite(str(art),image)
    recipe={'fps':24,'frames':24,'size':[160,120],'sources':{'opening':str(source),'performance':str(source),'ending':str(source)},'performance':[0,24,'performance',0],'opening':[0,6,'opening',12],'ending':[18,6,'ending',30],'layers':{'opening':{'mode':'projection','asset':str(art),'quad':[[25,20],[135,20],[135,80],[25,80]],'title':'reveal'},'ending':{'mode':'warp','amount':.1}},'audio':str(source)}
    r=render_recipe(recipe,target);assert r['frames']==24;assert r['audio_copy'];assert len(r['shots'])==3
    def pcm(path):return subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-map','0:a:0','-t','0.9','-f','s16le','-acodec','pcm_s16le','pipe:1'],timeout=30)
    assert pcm(target)==pcm(source) and len(pcm(target))>80000
    before=target.read_bytes();bad=copy.deepcopy(recipe);bad['ending']=[18,6,'ending',100]
    with pytest.raises(ValueError):render_recipe(bad,target)
    assert target.read_bytes()==before
    assert not list(tmp_path.glob('.motion-scene-*'))
    with pytest.raises(ValueError):render_recipe(recipe,source)
