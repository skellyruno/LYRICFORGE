import json
import subprocess
import pytest
import studio_media_probe as m


def test_cache_version_and_isolation(tmp_path):
    path=tmp_path/'media.mp4'
    def encode(color):
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i',f'color={color}:s=160x90:r=30:d=1','-c:v','libx264','-threads','1',str(path)],check=True)
    encode('red');calls=[]
    def probe(p):
        calls.append(p)
        return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(p)]))
    inspect=m.cached_probe(probe);first=inspect(path);first['streams'].clear()
    assert len(inspect(path)['streams'])==1 and len(calls)==1
    encode('blue');assert inspect(path)['streams'][0]['width']==160 and len(calls)==2
    assert inspect.cache_info().hits==1
    path.unlink()
    with pytest.raises(ValueError,match='Missing'):inspect(path)


def test_mutation_during_probe(tmp_path):
    p=tmp_path/'media';p.write_bytes(b'old')
    def probe(path):path.write_bytes(b'new data');return {'duration':1}
    with pytest.raises(ValueError,match='changed'):m.cached_probe(probe)(p)


def test_actual_packet_clock(tmp_path):
    p=tmp_path/'video.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=160x90:r=30:d=2','-c:v','libx264','-threads','1','-video_track_timescale','30000',str(p)],check=True)
    raw=subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_packets','-show_entries','packet=pts','-of','json',str(p)])
    packets=json.loads(raw)['packets'];assert m.canonical_pts(packets,'1/30000',60)
    assert m.canonical_pts(list(reversed(packets)),'1/30000',60)
    bad=[dict(x) for x in packets];bad[3]['pts']=int(bad[3]['pts'])+50
    assert not m.canonical_pts(bad,'1/30000',60)
    assert not m.canonical_pts(packets[:-1],'1/30000',60)
    assert not m.canonical_pts(packets,'1/0',60)
    assert m.canonical_pts([{'pts':round(i*1000/30)} for i in range(60)],'1/1000',60)
