"""Publish reviewed sequence exports as one discoverable bundle.

The MP4 is the commit marker; sidecars are not served before it exists.
Keep staging on the same volume, never replace an existing completed export.
"""
from pathlib import Path
import os
import re
import tempfile
from contextlib import contextmanager
from studio_atomic_publish import publish_staged

EXTENSIONS=('.vtt','.ass','.json','.mp4')


@contextmanager
def workspace(destination, *, cancel=lambda:None):
    target=Path(destination)
    if not re.fullmatch(r'sequence-[a-f0-9]{32}\.mp4',target.name):
        raise ValueError('Invalid export identity')
    if any(target.with_suffix(ext).exists() or target.with_suffix(ext).is_symlink() for ext in EXTENSIONS):
        raise ValueError('Export identity already exists')
    with tempfile.TemporaryDirectory(prefix='.sequence-export-',dir=target.parent) as tmp:
        staged=Path(tmp)/target.name
        yield staged
        if any(not p.is_file() or p.is_symlink() or not p.stat().st_size for p in (staged,staged.with_suffix('.vtt'))):
            raise RuntimeError('Export bundle incomplete')
        files=[]
        for ext in EXTENSIONS:
            p=staged.with_suffix(ext)
            if p.exists() or p.is_symlink():
                if not p.is_file() or p.is_symlink() or not p.stat().st_size:
                    raise RuntimeError('Invalid export sidecar')
                files.append((p,target.with_suffix(ext)))
        cancel()
        published=[]
        try:
            # The final video is the only publication marker. Roll back only
            # paths created by this transaction if a move fails.
            for src,dst in files:
                if dst.exists() or dst.is_symlink():raise ValueError('Export identity already exists')
                cancel()
                publish_staged(src,dst);published.append(dst)
        except BaseException:
            for p in reversed(published):p.unlink(missing_ok=True)
            raise


def available(root,filename):
    if not re.fullmatch(r'[a-f0-9]{32}\.(mp4|vtt|ass|json)',filename):return None
    path=Path(root)/('sequence-'+filename);marker=path.with_suffix('.mp4')
    if not marker.is_file() or marker.is_symlink() or not path.is_file() or path.is_symlink():return None
    return path
