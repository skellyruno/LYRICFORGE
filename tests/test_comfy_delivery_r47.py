import sys
import time
import pytest
from studio_comfy_delivery import publish_new, run_conform, verify_clock


def video(path, rate):
    run_conform(['ffmpeg','-v','error','-nostdin','-f','lavfi','-i',
                 f'testsrc2=s=160x90:r={rate}', '-frames:v','30','-an',
                 '-c:v','libx264','-threads','1','-video_track_timescale','30000',str(path)], lambda:None)


def test_actual_clock_and_no_clobber(tmp_path):
    good=tmp_path/'good.mp4';video(good,30);verify_clock(good,30)
    with pytest.raises(ValueError,match='timestamps'):verify_clock(good,29)
    bad=tmp_path/'bad.mp4';video(bad,24)
    with pytest.raises(ValueError,match='timestamps'):verify_clock(bad,30)
    expected=good.read_bytes()
    out=tmp_path/'published.mp4';publish_new(good,out)
    assert out.read_bytes()==expected
    with pytest.raises(ValueError,match='overwrite'):publish_new(bad,out)
    assert out.read_bytes()==expected


def test_cancel_reaps_process(tmp_path):
    marker=tmp_path/'finished';start=time.monotonic()
    def cancel():
        if time.monotonic()-start>.2:raise RuntimeError('cancelled')
    with pytest.raises(RuntimeError,match='cancelled'):
        run_conform([sys.executable,'-c',f'import time; time.sleep(2); open({str(marker)!r},"w").close()'],cancel)
    assert time.monotonic()-start<1.5 and not marker.exists()


def test_timeout_and_failed_process():
    with pytest.raises(TimeoutError):
        run_conform([sys.executable,'-c','import time; time.sleep(2)'],lambda:None,timeout=.1)
    with pytest.raises(ValueError,match='fixture failure'):
        run_conform([sys.executable,'-c','import sys; sys.stderr.write("fixture failure"); sys.exit(2)'],lambda:None)


def test_destination_symlink_not_followed(tmp_path):
    source=tmp_path/'source';source.write_bytes(b'new')
    old=tmp_path/'old';old.write_bytes(b'old')
    target=tmp_path/'target'
    try:target.symlink_to(old)
    except OSError:pytest.skip('Symlink unavailable')
    with pytest.raises(ValueError,match='overwrite'):publish_new(source,target)
    assert target.is_symlink() and old.read_bytes()==b'old'
