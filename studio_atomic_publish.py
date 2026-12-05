"""Same-volume, no-replace publication of completed staging files.

Windows rename refuses existing targets (including on filesystems without
hard links). POSIX rename can replace an existing target, so use an atomic
hard link there. The caller owns temporary-directory cleanup; the staging
path may cease to exist after successful publication.
"""
import os
from pathlib import Path


def publish_staged(source, target):
    src, dst = Path(source), Path(target)
    if src.is_symlink() or not src.is_file():
        raise ValueError('Publication requires a regular staging file')
    if dst.exists() or dst.is_symlink():
        raise FileExistsError('Publication target already exists: ' + dst.name)
    if os.name == 'nt':
        os.rename(src, dst)
    else:
        os.link(src, dst)
