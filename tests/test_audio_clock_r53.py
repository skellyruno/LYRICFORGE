import json
import subprocess
import pytest
from studio_audio_clock import canonical_audio_packets


def test_exact_clock_priming_and_short_tail():
    packets=[{'pts':-1024,'duration':1024}]+[{'pts':i,'duration':min(1024,38400-i)} for i in range(0,38400,1024)]
    assert canonical_audio_packets(packets,'1/48000',24)
    assert canonical_audio_packets(packets[1:],'1/48000',24)
    assert not canonical_audio_packets(packets[:3]+packets[4:],'1/48000',24)
    assert not canonical_audio_packets(packets+[packets[-1]],'1/48000',24)
    assert not canonical_audio_packets(packets[:-1],'1/48000',24)
    assert not canonical_audio_packets(packets,'1/44100',24)


@pytest.mark.parametrize('frames',[24,31,90,300])
def test_actual_aac_packets(tmp_path,frames):
    path=tmp_path/'clock.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=440:sample_rate=48000',
                    '-af',f'atrim=end_sample={frames*1600}','-c:a','aac','-movie_timescale','48000',str(path)],check=True,timeout=20)
    data=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_packets',
                            '-show_entries','packet=pts,duration:stream=time_base','-of','json',str(path)],timeout=20))
    assert canonical_audio_packets(data['packets'],data['streams'][0]['time_base'],frames),data['packets'][-1]
