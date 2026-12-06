import subprocess
import pytest
from studio_scene_runtime import configure_bundled, shipped_backend, verify_payload


def fixture(root):
    paths = ['tools/ffprobe.exe', 'tools/ffmpeg.exe', 'tools/skell-scene-renderer.exe',
             'cinematic_scenes/renderer.c', 'cinematic_scenes/renderer-wgl.h',
             'cinematic_scenes/chamber.frag', 'cinematic_scenes/lock.frag',
             'cinematic_scenes/seal.frag', 'cinematic_scenes/stage.frag',
             'studio_stage_scene.py', 'studio_sentinel.py']
    for name in paths:
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'fixture')


def test_bundle_default_preserves_override(tmp_path):
    env = {}
    configure_bundled(tmp_path, env)
    assert not env
    fixture(tmp_path)
    configure_bundled(tmp_path, env)
    assert env['SKELL_SCENE_RENDERER'] == str(shipped_backend(tmp_path))
    env['SKELL_SCENE_RENDERER'] = 'operator-renderer'
    configure_bundled(tmp_path, env)
    assert env['SKELL_SCENE_RENDERER'] == 'operator-renderer'


def test_payload_and_reported_graphics_state(tmp_path):
    fixture(tmp_path)
    def run(args, **kw):
        arg = args[-1]
        if arg == '--probe':
            return subprocess.CompletedProcess(args, 78, b'', b'SKELL_WGL_UNAVAILABLE')
        return subprocess.CompletedProcess(args, 0, {'--stream-probe': b'SKELL_STREAM_V1', '--stage-probe': b'SKELL_STAGE_V1'}[arg], b'')
    assert verify_payload(tmp_path, run=run) == {'protocol': 'verified', 'graphics': 'unavailable'}
    (tmp_path / 'tools/ffprobe.exe').unlink()
    with pytest.raises(RuntimeError, match='ffprobe'):
        verify_payload(tmp_path, run=run)


def test_invalid_protocol_and_graphics_fail(tmp_path):
    fixture(tmp_path)
    with pytest.raises(RuntimeError, match='protocol'):
        verify_payload(tmp_path, run=lambda args, **kw: subprocess.CompletedProcess(args, 0, b'wrong', b''))
    def run(args, **kw):
        arg = args[-1]
        if arg == '--probe':
            return subprocess.CompletedProcess(args, 1, b'', b'driver crashed')
        return subprocess.CompletedProcess(args, 0, {'--stream-probe': b'SKELL_STREAM_V1', '--stage-probe': b'SKELL_STAGE_V1'}[arg], b'')
    with pytest.raises(RuntimeError, match='graphics probe failed'):
        verify_payload(tmp_path, run=run)
