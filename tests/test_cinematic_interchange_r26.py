import subprocess
import wave
import xml.etree.ElementTree as ET
import pytest
import studio_cinematic_interchange as nle


def fixture(tmp_path):
    p=tmp_path/'source & camera.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=30:d=3','-c:v','libx264','-threads','1',str(p)],check=True)
    a=tmp_path/'music.wav'
    with wave.open(str(a),'wb') as f:f.setparams((2,2,48000,144000,'NONE','not compressed'));f.writeframes(bytes(144000*4))
    assets={'source':{'path':p,'duration':3,'has_video':True},'music':{'path':a,'duration':3,'has_audio':True}}
    state={'base':{'frames':60,'pieces':[{'asset':'source','start':10,'length':30,'audio':'music','audio_start':0},{'asset':'source','start':45,'length':30,'audio':None,'audio_start':0}]},'layers':[{'kind':'music','id':'score','asset':'music','at':10,'length':40,'offset':20,'gain':.7,'duck':True},{'kind':'title','id':'title'}],'transitions':[]}
    return state,assets


def test_real_media_xml_and_clock(tmp_path):
    state,a=fixture(tmp_path);r=nle.export(state,a,name='A & B');root=ET.fromstring(r['xml']);assert root.attrib['version']=='5'
    assert root.findtext('sequence/name')=='A & B'
    v=root.findall('./sequence/media/video/track/clipitem');au=root.findall('./sequence/media/audio/track/clipitem')
    assert [(x.findtext('start'),x.findtext('end'),x.findtext('in'),x.findtext('out')) for x in v]==[('0','30','10','40'),('30','60','45','75')]
    assert [(x.findtext('start'),x.findtext('in')) for x in au]==[('0','0'),('10','20')]
    assert v[0].findtext('file/pathurl').endswith('source%20%26%20camera.mp4')
    assert v[0].find('file').attrib==v[1].find('file').attrib
    assert any('ducking' in w for w in r['report']['warnings']) and any('title not transferred' in w for w in r['report']['warnings'])
    assert nle.export(state,a,name='A & B')==r


def test_reject_noncanonical_timing(tmp_path):
    state,a=fixture(tmp_path)
    def inspect(asset):
        rows=nle.probe(asset)
        for s in rows:
            if s['codec_type']=='video':s['avg_frame_rate']='24/1'
        return rows
    with pytest.raises(ValueError,match='30fps'):nle.export(state,a,inspect=inspect)
    state['base']['pieces'][1]['start']=70
    with pytest.raises(ValueError,match='exceeds'):nle.export(state,a)


def test_reject_nominal_rate_without_clock_proof(tmp_path):
    state,a=fixture(tmp_path)
    def inspect(asset):
        rows=nle.probe(asset)
        for stream in rows:
            if stream['codec_type']=='video':stream['skell_clock_verified']=False
        return rows
    with pytest.raises(ValueError,match='30fps'):nle.export(state,a,inspect=inspect)
