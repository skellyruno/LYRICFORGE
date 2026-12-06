import pytest
import studio_export_bundle as b


def test_publication_and_failure(tmp_path):
    target=tmp_path/('sequence-'+'a'*32+'.mp4')
    name=target.name.removeprefix('sequence-')
    with pytest.raises(RuntimeError,match='review failed'):
        with b.workspace(target) as p:
            p.write_bytes(b'video');p.with_suffix('.vtt').write_text('WEBVTT\n')
            assert b.available(tmp_path,name) is None
            raise RuntimeError('review failed')
    assert not list(tmp_path.iterdir())
    with b.workspace(target) as p:
        p.write_bytes(b'video');p.with_suffix('.vtt').write_text('WEBVTT\n');p.with_suffix('.ass').write_text('caption')
    assert b.available(tmp_path,name)==target
    assert b.available(tmp_path,name.replace('.mp4','.ass')).read_text()=='caption'
    with pytest.raises(ValueError,match='already exists'):
        with b.workspace(target):pass
    assert target.read_bytes()==b'video'


def test_cancel_incomplete_and_rollback(tmp_path,monkeypatch):
    target=tmp_path/('sequence-'+'b'*32+'.mp4')
    with pytest.raises(RuntimeError,match='incomplete'):
        with b.workspace(target) as p:p.write_bytes(b'video')
    def cancel():raise RuntimeError('cancelled')
    with pytest.raises(RuntimeError,match='cancelled'):
        with b.workspace(target,cancel=cancel) as p:
            p.write_bytes(b'video');p.with_suffix('.vtt').write_text('WEBVTT\n')
    assert not list(tmp_path.iterdir())
    real=b.publish_staged
    def fail(src,dst):
        if dst==target:raise OSError('disk error')
        real(src,dst)
    monkeypatch.setattr(b,'publish_staged',fail)
    with pytest.raises(OSError,match='disk error'):
        with b.workspace(target) as p:
            p.write_bytes(b'video');p.with_suffix('.vtt').write_text('WEBVTT\n')
    assert not list(tmp_path.iterdir())
    target.with_suffix('.vtt').write_text('orphan')
    assert b.available(tmp_path,'b'*32+'.vtt') is None


def test_concurrent_destination_not_overwritten(tmp_path,monkeypatch):
    target=tmp_path/('sequence-'+'c'*32+'.mp4')
    real=b.publish_staged
    def race(src,dst):
        if dst==target:dst.write_bytes(b'other export')
        real(src,dst)
    monkeypatch.setattr(b,'publish_staged',race)
    with pytest.raises(FileExistsError):
        with b.workspace(target) as p:
            p.write_bytes(b'video');p.with_suffix('.vtt').write_text('WEBVTT\n')
    assert target.read_bytes()==b'other export'
    assert not target.with_suffix('.vtt').exists()
