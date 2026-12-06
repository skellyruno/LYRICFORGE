import contextlib
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import subprocess
import threading
import wave
from PIL import Image
import pytest
import studio_talkinghead as t


@pytest.fixture(scope='module')
def media(tmp_path_factory):
    p=tmp_path_factory.mktemp('talkinghead');face=p/'face.png';audio=p/'voice.wav';video=p/'fixture.mp4'
    Image.new('RGB',(256,256),(90,110,150)).save(face)
    with wave.open(str(audio),'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(bytes(96000))
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=256x256:r=25:d=2','-c:v','libx264','-threads','1',str(video)],check=True)
    return face,audio,video.read_bytes()


@contextlib.contextmanager
def server(video,*,replace=False,busy=False):
    log=[];ident='a'*32
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def send(self,data,status=200):
            typ='video/mp4' if isinstance(data,bytes) else 'application/json';b=data if isinstance(data,bytes) else json.dumps(data).encode()
            self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
        def do_GET(self):
            if self.path=='/api/health':self.send({'status':'ok','busy':busy})
            elif self.path=='/api/jobs/current':self.send({'id':'b'*32 if replace and 'download' in log else ident,'status':'complete'})
            elif self.path=='/api/result':log.append('download');self.send(video)
            else:self.send_error(404)
        def do_POST(self):
            assert self.path=='/api/jobs';body=self.rfile.read(int(self.headers['Content-Length']));parts=BytesParser(policy=default).parsebytes(('Content-Type: '+self.headers['Content-Type']+'\r\n\r\n').encode()+body)
            fields={p.get_param('name',header='content-disposition'):p.get_payload(decode=True) for p in parts.iter_parts()}
            assert fields['face'].startswith(b'\x89PNG') and fields['audio'].startswith(b'RIFF') and fields['emotion']==b'happy';log.append('submit');self.send({'id':ident,'status':'queued'},202)
    s=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=s.serve_forever,daemon=True);thread.start()
    try:yield s.server_port,log
    finally:s.shutdown();s.server_close();thread.join(3)


def test_real_http_and_frame_conform(media,tmp_path):
    face,audio,video=media;out=tmp_path/'take.mp4'
    with server(video) as (port,log):
        result=t.render(face,audio,out,port=port,frames=60,layout='portrait',emotion='happy')
        assert log==['submit','download'] and result['frames']==60 and result['job_id']=='a'*32
        t.check(out,60,720,1280)
        with pytest.raises(FileExistsError):t.render(face,audio,out,port=port,frames=60,emotion='happy')


def test_race_busy_and_input_guards(media,tmp_path):
    face,audio,video=media;out=tmp_path/'take.mp4'
    with server(video,replace=True) as (port,log):
        with pytest.raises(ValueError,match='replaced'):t.render(face,audio,out,port=port,frames=60,emotion='happy')
        assert not out.exists()
    with server(video,busy=True) as (port,log):
        with pytest.raises(ValueError,match='idle'):t.render(face,audio,out,port=port,frames=60,emotion='happy')
        with pytest.raises(ValueError,match='exact shot-duration'):t.render(face,audio,out,port=port,frames=59,emotion='happy')
        assert not log and not out.exists()


def test_picture_assembly_keeps_source_audio(media,tmp_path):
    import studio_sequence as seq
    import studio_sequence_render as renderer
    import studio_sequence_deep_review as deep
    face,audio,video=media;take=tmp_path/'take.mp4';source=tmp_path/'source.mp4';out=tmp_path/'edit.mp4'
    with server(video) as (port,_):t.render(face,audio,take,port=port,frames=60,emotion='happy')
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=black:s=640x360:r=30:d=2','-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=2','-c:v','libx264','-threads','1','-c:a','aac',str(source)],check=True)
    assets={'source':{'path':source,'duration':2.,'has_video':True,'has_audio':True},'take':{'path':take,'duration':2.,'has_video':True,'has_audio':False}}
    state=seq.apply(seq.initial(assets),{'op':'assemble-picture','edits':[{'asset':'take','at':0,'length':60,'offset':0}]},assets)
    assert state['base']['pieces'][0]['audio']=='source'
    result=renderer.render(state,assets,out,width=640,height=360)
    assert result['review']['frames']==60 and result['review']['presentation_clock_verified']
    report=deep.review(out,60)
    assert report['decoded_frames']==60 and report['integrated_lufs'] is not None
    import numpy as np
    def pcm(p):return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-vn','-ac','1','-ar','48000','-t','2','-f','f32le','-']),dtype='<f4')
    a,b=pcm(source),pcm(out);n=min(len(a),len(b));assert n>=95000 and np.corrcoef(a[2000:n-2000],b[2000:n-2000])[0,1]>.99


def test_cancel_after_download_never_publishes(media,tmp_path):
    face,audio,video=media;out=tmp_path/'cancelled.mp4'
    with server(video) as (port,log):
        def cancel():
            if 'download' in log:raise RuntimeError('Cancelled')
        with pytest.raises(RuntimeError,match='Cancelled'):t.render(face,audio,out,port=port,frames=60,emotion='happy',cancel=cancel)
        assert not out.exists()
