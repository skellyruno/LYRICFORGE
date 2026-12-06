"""Checks for the shipped native scene runtime. External providers stay opt-in."""
from pathlib import Path
import os
import subprocess


def shipped_backend(root):
    return Path(root) / 'tools' / 'skell-scene-renderer.exe'


def configure_bundled(root, environ):
    backend = shipped_backend(root)
    if backend.is_file() and not backend.is_symlink():
        environ.setdefault('SKELL_SCENE_RENDERER', str(backend))


def verify_payload(root, *, run=subprocess.run):
    root = Path(root)
    resources = ['tools/ffprobe.exe', 'tools/ffmpeg.exe', 'tools/skell-scene-renderer.exe',
                 'cinematic_scenes/renderer.c', 'cinematic_scenes/renderer-wgl.h',
                 'cinematic_scenes/chamber.frag', 'cinematic_scenes/lock.frag',
                 'cinematic_scenes/seal.frag', 'cinematic_scenes/stage.frag',
                 'studio_stage_scene.py', 'studio_sentinel.py']
    for name in resources:
        p = root / name
        if p.is_symlink() or not p.is_file() or not p.stat().st_size:
            raise RuntimeError('Missing cinematic payload: ' + name)
    options = {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)} if os.name == 'nt' else {}
    exe = str(shipped_backend(root))
    for arg, expected in [('--stream-probe', b'SKELL_STREAM_V1'), ('--stage-probe', b'SKELL_STAGE_V1')]:
        r = run([exe, arg], capture_output=True, timeout=15, **options)
        if r.returncode or r.stdout.strip() != expected:
            raise RuntimeError('Bundled renderer protocol unavailable: ' + arg)
    probe = run([exe, '--probe'], capture_output=True, timeout=30, **options)
    if probe.returncode == 78 and b'SKELL_WGL_UNAVAILABLE' in probe.stderr:
        return {'protocol': 'verified', 'graphics': 'unavailable'}
    if probe.returncode or b'Renderer ' not in probe.stderr or b'GL ' not in probe.stderr:
        raise RuntimeError('Bundled renderer graphics probe failed: ' + probe.stderr.decode(errors='replace')[-300:])
    return {'protocol': 'verified', 'graphics': 'available'}
