import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import subprocess
import threading
import uuid
import pytest
import studio_comfy_takes as c


def template():
    return {'graph':{'1':{'class_type':'TrustedFixture','inputs':{'text':'$SKELL_TEXT','seed':'$SKELL_SEED','length':'$SKELL_FRAMES','image':'$SKELL_REFERENCE_1'}},'2':{'class_type':'SaveVideo','inputs':{'video':['1',0]}}},'output_node':'2','fps':24,'width':640,'height':360,'references':1}


def media(tmp_path):
    clip=tmp_path/'fixture.mp4';png=tmp_path/'reference.png'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=640x360:r=24:d=1.1','-c:v','libx264','-threads','1',str(clip)],check=True)
    subprocess.run(['ffmpeg','-v','error','-i',str(clip),'-frames:v','1','-vf','scale=384:216','-threads','1',str(png)],check=True)
    return clip.read_bytes(),png.read_bytes()


@contextlib.contextmanager
def fixture_server(data,png,*,hold=False):
    log=[];ident=str(uuid.uuid4())
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def send(self,body,typ='application/json'):
            if typ=='application/json':body=json.dumps(body).encode()
            self.send_response(200);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        def do_POST(self):
            body=self.rfile.read(int(self.headers['Content-Length']))
            if self.path=='/upload/image':
                name=re.search(rb'filename="([^"]+)"',body).group(1).decode();assert png in body;log.append(('upload',name));self.send({'name':name,'subfolder':'','type':'input'})
            elif self.path=='/prompt':log.append(('prompt',json.loads(body)));self.send({'prompt_id':ident})
            elif self.path=='/queue':log.append(('delete',json.loads(body)));self.send({})
            else:self.send_error(404)
        def do_GET(self):
            if self.path.startswith('/object_info/'):
                name=self.path.rsplit('/',1)[1]
                self.send({name:{'input':{'required':{}}}} if name in ('TrustedFixture','SaveVideo') else {})
            elif self.path=='/history/'+ident:
                log.append(('history',ident));self.send({} if hold else {ident:{'status':{'status_str':'success','completed':True},'outputs':{'2':{'gifs':[{'filename':'take.mp4','subfolder':'generated','type':'output'}]}}}})
            elif self.path=='/view?filename=take.mp4&subfolder=generated&type=output':log.append(('view',self.path));self.send(data,'video/mp4')
            else:self.send_error(404)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield server.server_port,log,ident
    finally:server.shutdown();server.server_close();thread.join(3)


def setup(tmp_path,monkeypatch,port):
    root=tmp_path/'workflows';root.mkdir();path=root/'take.json';path.write_text(json.dumps(template()))
    monkeypatch.setenv('SKELL_COMFY_WORKFLOWS',str(root));monkeypatch.setenv('SKELL_COMFY_PORT',str(port));return path


def test_real_http_contract_and_video_conform(tmp_path,monkeypatch):
    data,png=media(tmp_path)
    with fixture_server(data,png) as (port,log,ident):
        p=setup(tmp_path,monkeypatch,port);assert c.catalog()==[{'id':'take','references':1,'fps':24,'width':640,'height':360}]
        out=tmp_path/'conformed.mp4';progress=[];result=c.render('take','A cinematic performance',7,30,[png],out,progress=progress.append)
        assert result['reference_sha256']==[hashlib.sha256(png).hexdigest()] and result['template_sha256']==hashlib.sha256(p.read_bytes()).hexdigest()
        assert result['prompt_id']==ident and progress==[15,75,100]
        from studio_mp4_layout import faststart
        assert faststart(out)
        assert log[1][1]['prompt']['1']['inputs']=={'text':'A cinematic performance','seed':7,'length':24,'image':log[0][1]}
        assert [x[0] for x in log]==['upload','prompt','history','view']
        v=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out)]))['streams'];assert len(v)==1 and int(v[0]['nb_frames'])==30 and v[0]['avg_frame_rate']=='30/1'


def test_cancel_only_own_queue_and_no_publication(tmp_path,monkeypatch):
    data,png=media(tmp_path)
    with fixture_server(data,png,hold=True) as (port,log,ident):
        setup(tmp_path,monkeypatch,port);out=tmp_path/'cancelled.mp4'
        def cancel():
            if any(row[0]=='history' for row in log):raise RuntimeError('cancelled')
        with pytest.raises(RuntimeError,match='cancelled'):c.render('take','Performance',1,30,[png],out,cancel=cancel)
        assert not out.exists() and log[-1]==('delete',{'delete':[ident]})


def test_template_and_output_guards(tmp_path,monkeypatch):
    path=setup(tmp_path,monkeypatch,8188);t=template();del t['graph']['1']['inputs']['image'];path.write_text(json.dumps(t));assert c.catalog()==[]
    with pytest.raises(ValueError,match='bind'):c.read_template(path)
    t=template();t['graph']['1']['inputs']['text']='prefix $SKELL_TEXT';path.write_text(json.dumps(t));assert c.catalog()==[]
    with pytest.raises(ValueError,match='reference count'):c.bind(template(),'text',1,30,[])
    with pytest.raises(ValueError,match='Unsafe'):c.output_file({'outputs':{'2':{'videos':[{'filename':'take.mp4','subfolder':'../secret','type':'output'}]}}},'2')
    with pytest.raises(ValueError,match='exactly one'):c.output_file({'outputs':{'2':{'images':[{'filename':'not-video.png'}]}}},'2')
    assert c.Client(8188).port==8188


def test_native_grid_http_and_pinned_recipe(tmp_path,monkeypatch):
    data,png=media(tmp_path)
    with fixture_server(data,png) as (port,log,ident):
        p=setup(tmp_path,monkeypatch,port)
        t=template();t['frame_grid']={'first':9,'step':8,'last':49}
        p.write_text(json.dumps(t))
        version=c.catalog(versions=True)[0]['sha256']
        out=tmp_path/'native-grid.mp4'
        settings=c.render('take','Performance',4,30,[png],out,expected_version=version)
        assert settings['native_frames']==25 and settings['frames']==30
        assert log[1][1]['prompt']['1']['inputs']['length']==25
        rows=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out)]))['streams']
        assert len(rows)==1 and int(rows[0]['nb_frames'])==30 and rows[0]['avg_frame_rate']=='30/1'
        p.write_text(json.dumps(t,indent=2));before=len(log)
        with pytest.raises(ValueError,match='Workflow changed'):
            c.render('take','Performance',4,30,[png],tmp_path/'stale.mp4',expected_version=version)
        assert len(log)==before and not (tmp_path/'stale.mp4').exists()

def test_strict_admission_no_upload_for_missing_node(tmp_path,monkeypatch):
    data,png=media(tmp_path)
    with fixture_server(data,png) as (port,log,ident):
        path=setup(tmp_path,monkeypatch,port)
        assert c.check_runtime('take')['status']=='compatible'
        t=template();t['graph']['1']['class_type']='MissingRuntimeNode'
        path.write_text(json.dumps(t));monkeypatch.setenv('SKELL_COMFY_PREFLIGHT','1')
        out=tmp_path/'unavailable.mp4'
        with pytest.raises(ValueError,match='Missing node class'):c.render('take','Performance',1,30,[png],out)
        assert not out.exists() and not log
