"""Same-volume, atomic no-replace publication of completed staging files.

Use Windows rename or Linux renameat2(RENAME_NOREPLACE) when supported.
Other POSIX filesystems use an atomic hard link; never emulate this with
an exists-check followed by an overwriting rename.
"""
import errno
import os
from pathlib import Path
import sys


def _linux_rename_noreplace(src, dst):
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, 'renameat2', None)
    if rename is None:
        return False
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(src), -100, os.fsencode(dst), 1) == 0:
        return True
    error = ctypes.get_errno()
    if error in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
        return False
    raise OSError(error, os.strerror(error), str(dst))


def publish_staged(source, target):
    src, dst = Path(source), Path(target)
    if src.is_symlink() or not src.is_file():
        raise ValueError('Publication requires a regular staging file')
    if dst.exists() or dst.is_symlink():
        raise FileExistsError('Publication target already exists: ' + dst.name)
    if os.name == 'nt':
        os.rename(src, dst)
    elif sys.platform == 'linux' and _linux_rename_noreplace(src, dst):
        return
    else:
        os.link(src, dst)
