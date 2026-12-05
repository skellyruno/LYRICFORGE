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
