import os
import sys
import numpy as np
import subprocess
import pytest
import studio_emblem_takes as e
import studio_blender_takes as takes


def test_optional_provider_and_guards(tmp_path,monkeypatch):
    monkeypatch.delenv('SKELL_EMBLEM_PYTHON',raising=False)
    assert e.configured() is None
    with pytest.raises(ValueError,match='Configure'):e.render('wide',24,'preview','orbit','steel',tmp_path/'x.mp4')
    monkeypatch.setenv('SKELL_EMBLEM_PYTHON',sys.executable)
    assert e.configured()
    for args in [('wide',23,'preview','orbit','steel'),('wide',24,'4k','orbit','steel'),('wide',24,'preview','arbitrary','steel')]:
        with pytest.raises(ValueError,match='Invalid'):e.render(*args,tmp_path/'x.mp4')
    def cancel():raise RuntimeError('cancelled')
    with pytest.raises(RuntimeError,match='cancelled'):e.render('wide',24,'preview','orbit','steel',tmp_path/'x.mp4',cancel=cancel)
    assert not (tmp_path/'x.mp4').exists()


@pytest.mark.skipif(os.environ.get('SKELL_REQUIRE_EMBLEM')!='1',reason='Optional VTK runtime exercised in dedicated cinematic CI')
def test_real_emblem_take_and_registry(tmp_path,monkeypatch):
    monkeypatch.setenv('SKELL_EMBLEM_PYTHON',sys.executable)
    out=tmp_path/'actual.mp4';progress=[]
    settings=e.render('medium',24,'preview','push','transform',out,progress=progress.append)
    takes.check(out,24,640,360)
    assert settings['frames']==24 and settings['motion']=='push' and progress==[5,95]
    asset=takes.publish(tmp_path,out,settings,1,[],provider='emblem')
    row=takes.assets(tmp_path,provider='emblem')[asset]
    assert row['has_audio'] is False and row['emblem_take']['settings']==settings
    frames=np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',str(out),'-f','rawvideo','-pix_fmt','rgb24','-threads','1','-']),np.uint8).reshape(-1,360,640,3)
    assert len(frames)==24 and np.mean(np.abs(frames[0].astype(float)-frames[-1]))>3
    with pytest.raises(FileExistsError):e.render('medium',24,'preview','push','transform',out)
    with row['path'].open('ab') as f:f.write(b'changed')
    with pytest.raises(ValueError,match='changed'):takes.assets(tmp_path,provider='emblem')
