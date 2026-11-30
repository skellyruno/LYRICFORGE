"""Immutable rendered scene clips for the existing saved sequence picture track.
Only successful non-preview project exports are registered, never arbitrary paths.
This is a baked picture asset, not an editable live participant effect.
"""
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

JOB = re.compile(r'[a-f0-9]{32}')
QUALITIES = ('720p', '1080p', 'native')
MAX_CLIPS = 64
MAX_BYTES = 128 * 1024 * 1024


def folder(root):
    root = Path(root).resolve(strict=True)
    p = root / 'participant-shots'
    if p.is_symlink() or (p.exists() and (not p.is_dir() or p.resolve().parent != root)):
        raise ValueError('Invalid scene export directory')
    return p


@lru_cache(maxsize=128)
def digest(path, size, mtime, ctime):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def fingerprint(p):
    s = p.stat()
    if p.is_symlink() or not p.is_file() or not 0 < s.st_size <= MAX_BYTES:
        raise ValueError('Invalid rendered scene file')
    return s.st_size, digest(str(p.resolve()), s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def verify_video(p, frames):
    """Independent exact video clock check; audio may have AAC priming/padding."""
    try:
        raw = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames',
                              '-show_entries', 'stream=nb_read_frames,width,height,avg_frame_rate,r_frame_rate,duration',
                              '-of', 'json', str(p)], capture_output=True, check=True, timeout=30).stdout
        v = json.loads(raw)['streams'][0]
        if (int(v['nb_read_frames']) != frames or v['avg_frame_rate'] != '24/1' or v['r_frame_rate'] != '24/1'
                or abs(float(v['duration']) - frames / 24) > .001
                or any(type(v[k]) is not int or not 32 <= v[k] <= 1920 or v[k] % 2 for k in ('width', 'height'))
                or v['width'] * 9 != v['height'] * 16):
            raise ValueError('Rendered scene clock or dimensions mismatch')
        return [v['width'], v['height']]
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, KeyError, IndexError, TypeError, ValueError) as e:
        raise ValueError('Could not verify rendered scene clock and dimensions') from e


def publish(root, job, staged, *, frames, quality, revision, start, cancel=lambda: None):
    """Publish immutable media and its sidecar; caller holds scene lock.
    A partially published clip is never visible to the sequence asset registry.
    """
    p = folder(root); staged = Path(staged)
    if (not isinstance(job, str) or not JOB.fullmatch(job) or quality not in QUALITIES
            or type(frames) is not int or not 6 <= frames <= 120
            or type(revision) is not int or revision < 0
            or type(start) not in (int, float) or not math.isfinite(start) or start < 0):
        raise ValueError('Invalid scene publication metadata')
    dest = p / (job + '.mp4'); marker = p / (job + '.scene.json')
    if dest.exists() or dest.is_symlink() or marker.exists() or marker.is_symlink():
        raise ValueError('Scene export already exists')
    if sum(1 for x in p.glob('*.scene.json')) >= MAX_CLIPS:
        raise ValueError('Project has reached its 64 rendered scene clip limit')
    size, sha = fingerprint(staged); dimensions = verify_video(staged, frames)
    if quality != 'native' and dimensions != {'720p': [1280, 720], '1080p': [1920, 1080]}[quality]:
        raise ValueError('Rendered scene quality mismatch')
    record = dict(schema=1, job=job, frames=frames, quality=quality, revision=revision,
                  source_start=float(start), size=size, sha256=sha, dimensions=dimensions)
    fd, temp = tempfile.mkstemp(prefix='.scene-clip-', dir=p); moved = False
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(record, f, allow_nan=False); f.flush(); os.fsync(f.fileno())
        cancel()
        os.replace(staged, dest); moved = True
        os.replace(temp, marker)
    except BaseException:
        if moved: dest.unlink(missing_ok=True)
        raise
    finally:
        Path(temp).unlink(missing_ok=True)
    return {'asset': 'scene-' + job, 'frames': frames * 30 // 24}


def assets(root):
    p = folder(root); out = {}
    if not p.exists(): return out
    markers = sorted(p.glob('*.scene.json'))
    if len(markers) > MAX_CLIPS: raise ValueError('Excessive scene clip registry')
    for marker in markers:
        job = marker.name.removesuffix('.scene.json')
        try:
            if not JOB.fullmatch(job) or marker.is_symlink() or not marker.is_file() or marker.stat().st_size > 4096:
                continue
            r = json.loads(marker.read_text(encoding='utf-8')); n = r['frames']; dims = r['dimensions']
            if (r['schema'] != 1 or r['job'] != job or type(n) is not int or not 6 <= n <= 120
                    or r['quality'] not in QUALITIES or type(r['revision']) is not int or r['revision'] < 0
                    or type(r['source_start']) not in (int, float) or not math.isfinite(r['source_start']) or r['source_start'] < 0
                    or not isinstance(dims, list) or len(dims) != 2
                    or any(type(v) is not int or not 32 <= v <= 1920 or v % 2 for v in dims)
                    or dims[0] * 9 != dims[1] * 16): continue
            media = p / (job + '.mp4')
            if fingerprint(media) != (r['size'], r['sha256']): continue
            out['scene-' + job] = dict(path=media, duration=n / 24, has_video=True, has_audio=False,
                                      music=False, keywords=[], approved_range=[0, n * 30 // 24],
                                      rendered_scene=True, source_start=r['source_start'], scene_revision=r['revision'],
                                      sha256=r['sha256'], dimensions=dims)
        except (OSError, ValueError, KeyError, TypeError, IndexError): continue
    return out
