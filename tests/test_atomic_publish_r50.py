import errno
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
import studio_atomic_publish as p


def test_no_overwrite_under_concurrent_publication(tmp_path):
    target = tmp_path / 'result.mp4'
    sources = [tmp_path / f'take-{i}' for i in range(8)]
    for i, source in enumerate(sources):
        source.write_bytes(bytes([i]) * 4096)
    gate = Barrier(len(sources))
    def attempt(source):
        expected = source.read_bytes()
        gate.wait(timeout=5)
        try:
            p.publish_staged(source, target)
            return expected
        except FileExistsError:
            return None
    with ThreadPoolExecutor(max_workers=len(sources)) as workers:
        winners = [x for x in workers.map(attempt, sources) if x is not None]
    assert len(winners) == 1 and target.read_bytes() == winners[0]


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux renameat2 proof')
def test_linux_without_hardlinks(tmp_path, monkeypatch):
    src = tmp_path / 'staged'; src.write_bytes(b'complete')
    dst = tmp_path / 'output'
    def unavailable(*args):
        raise OSError(errno.EOPNOTSUPP, 'hard links unavailable')
    monkeypatch.setattr(p.os, 'link', unavailable)
    p.publish_staged(src, dst)
    assert dst.read_bytes() == b'complete' and not src.exists()


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux fallback proof')
def test_unsupported_rename_falls_back_safely(tmp_path, monkeypatch):
    src = tmp_path / 'staged'; src.write_bytes(b'complete')
    dst = tmp_path / 'output'
    monkeypatch.setattr(p, '_linux_rename_noreplace', lambda *_: False)
    p.publish_staged(src, dst)
    assert src.read_bytes() == dst.read_bytes() == b'complete'
    dst.unlink()
    def unavailable(*args):
        raise OSError(errno.EOPNOTSUPP, 'hard links unavailable')
    monkeypatch.setattr(p.os, 'link', unavailable)
    with pytest.raises(OSError):
        p.publish_staged(src, dst)
    assert src.read_bytes() == b'complete' and not dst.exists()


def test_symlink_destination_not_followed(tmp_path):
    src = tmp_path / 'staged'; src.write_bytes(b'new')
    protected = tmp_path / 'old'; protected.write_bytes(b'old')
    dst = tmp_path / 'output'
    try:
        dst.symlink_to(protected)
    except OSError:
        pytest.skip('Symlink creation unavailable')
    with pytest.raises(FileExistsError):
        p.publish_staged(src, dst)
    assert dst.is_symlink() and protected.read_bytes() == b'old'
