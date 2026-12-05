"""Cancellable, exact-clock delivery of a generated take. No model dependencies."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from studio_media_probe import canonical_pts
from studio_atomic_publish import publish_staged


def run_conform(args, cancel, *, timeout=120):
    cancel()
    deadline = time.monotonic() + timeout
    with tempfile.TemporaryFile() as errors:
        with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=errors) as proc:
            try:
                while proc.poll() is None:
                    cancel()
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Generated take conform timed out')
                    time.sleep(.05)
                if proc.returncode:
                    errors.seek(max(0, errors.seek(0, os.SEEK_END)-1024))
                    raise ValueError('Generated take conform failed: '+errors.read().decode(errors='replace').strip())
                cancel()
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


def verify_clock(path, frames):
    if type(frames) is not int or not 24 <= frames <= 180:
        raise ValueError('Invalid generated take clock')
    try:
        raw = subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0',
            '-show_streams','-show_packets','-show_entries','stream=time_base:packet=pts',
            '-of','json',str(path)], timeout=20)
        if len(raw) > 256_000:
            raise ValueError('Generated take clock exceeds inspection budget')
        info = json.loads(raw)
        streams = info['streams']
        valid = len(streams) == 1 and canonical_pts(info['packets'], streams[0]['time_base'], frames)
    except (subprocess.SubprocessError, KeyError, TypeError, OSError) as exc:
        raise ValueError('Cannot verify generated take presentation clock') from exc
    if not valid:
        raise ValueError('Generated take has missing, duplicate or noncanonical presentation timestamps')


def publish_new(source, target):
    """Atomic no-clobber publication; both files must be on the same filesystem."""
    source, target = Path(source), Path(target)
    if source.is_symlink() or not source.is_file():
        raise ValueError('Generated take is not a regular file')
    try:
        publish_staged(source, target)
    except FileExistsError as exc:
        raise ValueError('Refusing to overwrite generated take') from exc
