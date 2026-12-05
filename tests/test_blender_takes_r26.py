import os
from pathlib import Path
import subprocess
import pytest
import studio_blender_takes as b


def test_catalog_and_registry(tmp_path,monkeypatch):
    root=tmp_path/'templates';root.mkdir();fake=tmp_path/'blender';fake.write_text('fixture')
    (root/'stage.blend').write_bytes(b'trusted fixture');(root/'Bad.blend').write_bytes(b'x')
    monkeypatch.setenv('SKELL_BLENDER',str(fake));monkeypatch.setenv('SKELL_BLENDER_TEMPLATES',str(root));assert b.catalog()==['stage']
    with pytest.raises(ValueError):b.render('../other','wide',24,'preview',0,tmp_path/'bad.mp4')
    p=tmp_path/'take.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=640x360:r=30:d=0.8','-c:v','libx264','-threads','1',str(p)],check=True)
    settings={'template':'stage','template_sha256':b.digest(root/'stage.blend'),'framing':'wide','frames':24,'width':640,'height':360,'seed':1}
    ident=b.publish(tmp_path,p,settings,1,['lead']);a=b.assets(tmp_path)[ident]
    assert a['duration']==.8 and a['blender_take']['references']==['lead'] and a['has_audio'] is False
    assert b.asset(tmp_path,ident)==a
    assert b.asset(tmp_path,'../outside') is None
    a['path'].write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):b.assets(tmp_path)


@pytest.mark.skipif(not os.environ.get('SKELL_TEST_BLENDER'),reason='Optional actual operator Blender runtime')
def test_real_blender_take(tmp_path,monkeypatch):
    exe=Path(os.environ['SKELL_TEST_BLENDER']);root=tmp_path/'templates';root.mkdir();p=root/'stage.blend'
    setup="import bpy; from mathutils import Vector; s=bpy.context.scene; s.cycles.samples=1; s.frame_start=1; c=s.camera; c.name='SKELL_WIDE'; c.location=(5,-7,4); c.rotation_euler=(Vector((0,0,0))-c.location).to_track_quat('-Z','Y').to_euler(); alt=c.copy(); alt.data=c.data.copy(); s.collection.objects.link(alt); alt.name='SKELL_WIDE_2'; alt.location=(-6,-5,3); alt.rotation_euler=(Vector((0,0,0))-alt.location).to_track_quat('-Z','Y').to_euler(); ob=bpy.data.objects['Cube']; ob.rotation_euler.z=0; ob.keyframe_insert(data_path='rotation_euler',frame=1); ob.rotation_euler.z=1.5; ob.keyframe_insert(data_path='rotation_euler',frame=24); bpy.ops.wm.save_as_mainfile(filepath="+repr(str(p))+")"
    subprocess.run([str(exe),'--background','--factory-startup','-t','2','--python-exit-code','1','--python-expr',setup],check=True,timeout=60,stdout=subprocess.DEVNULL)
    monkeypatch.setenv('SKELL_BLENDER',str(exe));monkeypatch.setenv('SKELL_BLENDER_TEMPLATES',str(root))
    output=tmp_path/'actual.mp4';r=b.render('stage','wide',24,'preview',1,output);b.check(output,24,640,360)
    ident=b.publish(tmp_path,output,r,1,[]);assert b.assets(tmp_path)[ident]['duration']==.8
    a=subprocess.check_output(['ffmpeg','-v','error','-i',str(output),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-threads','1','-'])
    z=subprocess.check_output(['ffmpeg','-v','error','-ss','0.7','-i',str(output),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-threads','1','-'])
    assert a!=z and len(a)==len(z)==640*360*3

    other=tmp_path/'alternate.mp4';r2=b.render('stage','wide',24,'preview',1,other,variant=2)
    assert r2['template_sha256']==r['template_sha256'] and r2['variant']==2
    first=subprocess.check_output(['ffmpeg','-v','error','-i',str(other),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-threads','1','-'])
    assert first!=a and len(first)==len(a)
    with pytest.raises(FileExistsError):b.render('stage','wide',24,'preview',1,output)
    # Actual Cycles render of the same authored animated scene; deliberately
    # one-sample fixture with denoising to keep CI bounded, not a quality benchmark.
    cycles=tmp_path/'cycles.mp4';r3=b.render('stage','wide',24,'720p',1,cycles)
    assert r3['engine']=='cycles-cpu' and r3['template_sha256']==r['template_sha256']
    b.check(cycles,24,1280,720)
    hd=tmp_path/'production-hd.mp4';hd_settings=b.render('stage','wide',24,'1080p',1,hd)
    b.check(hd,24,1920,1080)
    hd_id=b.publish(tmp_path,hd,hd_settings,1,[])
    assert b.assets(tmp_path)[hd_id]['blender_take']['settings']['width']==1920
    if os.environ.get('SCENE_PROOF_DIR'):
        import shutil
        proof=Path(os.environ['SCENE_PROOF_DIR']);proof.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(cycles,proof/'r50-blender-cycles-720p.mp4')
        shutil.copyfile(hd,proof/'r52-blender-cycles-1080p.mp4')


@pytest.mark.skipif(not os.environ.get('SKELL_TEST_BLENDER'),reason='Optional actual operator Blender runtime')
def test_authored_cinematic_stage_r53(tmp_path,monkeypatch):
    import numpy as np
    from studio_generated_quality import assess
    exe=Path(os.environ['SKELL_TEST_BLENDER']);root=tmp_path/'templates';root.mkdir()
    template=root/'liminal-stage.blend'
    script=Path(__file__).with_name('blender_stage_fixture_r53.py')
    subprocess.run([str(exe),'--background','--factory-startup','-t','2','--python-exit-code','1','--python',str(script),'--',str(template)],check=True,timeout=90,stdout=subprocess.DEVNULL)
    monkeypatch.setenv('SKELL_BLENDER',str(exe));monkeypatch.setenv('SKELL_BLENDER_TEMPLATES',str(root))
    main=tmp_path/'stage.mp4';alternate=tmp_path/'angle.mp4'
    settings=b.render('liminal-stage','wide',24,'720p',53,main)
    other=b.render('liminal-stage','wide',24,'preview',53,alternate,variant=2)
    assert settings['template_sha256']==other['template_sha256']
    assert assess(main,0,24) is not None and assess(alternate,0,24) is not None
    from studio_mp4_layout import faststart
    assert faststart(main) and faststart(alternate)
    def picture(path,at):
        return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-ss',str(at),'-i',str(path),'-frames:v','1','-vf','scale=96:54','-pix_fmt','rgb24','-f','rawvideo','-threads','1','-']),np.uint8).astype(np.float32)
    assert np.mean(np.abs(picture(main,0)-picture(main,.6)))>1.
    assert np.mean(np.abs(picture(main,0)-picture(alternate,0)))>2.
    ident=b.publish(tmp_path,main,settings,1,['stage'])
    assert b.assets(tmp_path)[ident]['blender_take']['references']==['stage']
    if os.environ.get('SCENE_PROOF_DIR'):
        import shutil
        proof=Path(os.environ['SCENE_PROOF_DIR']);proof.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(main,proof/'r53-authored-cycles-stage.mp4')
        shutil.copyfile(alternate,proof/'r53-authored-stage-angle.mp4')


@pytest.mark.skipif(os.environ.get('SKELL_REQUIRE_BLENDER_GPU')!='1',reason='Explicit configured physical Blender GPU required')
def test_physical_blender_gpu_r54(tmp_path,monkeypatch):
    from studio_cycles_device import device_policy
    from studio_generated_quality import assess
    device=device_policy('1080p',os.environ.get('SKELL_BLENDER_DEVICE','CPU'))
    assert device!='CPU','Explicit GPU backend required'
    exe=Path(os.environ['SKELL_TEST_BLENDER']);root=tmp_path/'templates';root.mkdir()
    template=root/'stage.blend';script=Path(__file__).with_name('blender_stage_fixture_r53.py')
    subprocess.run([str(exe),'--background','--factory-startup','-t','2','--python-exit-code','1','--python',str(script),'--',str(template)],check=True,timeout=90,stdout=subprocess.DEVNULL)
    monkeypatch.setenv('SKELL_BLENDER',str(exe));monkeypatch.setenv('SKELL_BLENDER_TEMPLATES',str(root))
    target=tmp_path/'gpu.mp4'
    result=b.render('stage','wide',24,'1080p',54,target)
    assert result['engine']=='cycles-gpu' and result['cycles_device']==device and result['device_names']
    b.check(target,24,1920,1080);assert assess(target,0,24) is not None
    if os.environ.get('SCENE_PROOF_DIR'):
        import json,shutil
        proof=Path(os.environ['SCENE_PROOF_DIR']);proof.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(target,proof/'r54-physical-blender-gpu.mp4')
        (proof/'r54-physical-blender-gpu.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
