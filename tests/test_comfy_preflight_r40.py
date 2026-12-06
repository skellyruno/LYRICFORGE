import json
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.request import urlopen
from studio_comfy_preflight import inspect_graph


def graph(model='approved.safetensors'):
    return {'1':{'class_type':'Loader','inputs':{'model':model}},'2':{'class_type':'Video Node','inputs':{'image':'$SKELL_REFERENCE_1','model':['1',0]}}}


def test_live_loopback_metadata():
    log=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def do_GET(self):
            log.append(self.path)
            data={'/object_info/Loader':{'Loader':{'input':{'required':{'model':[['approved.safetensors'],{}]}}}},'/object_info/Video%20Node':{'Video Node':{'input':{'required':{'image':[['other.png'],{}]}}}}}.get(self.path,{})
            b=json.dumps(data).encode();self.send_response(200);self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    def get(path,timeout):
        with urlopen('http://127.0.0.1:'+str(server.server_port)+path,timeout=timeout) as r:return json.load(r)
    try:
        assert inspect_graph(graph(),get)=={'status':'compatible','classes_checked':2,'issues':[]}
        bad=inspect_graph(graph('missing.safetensors'),get)
        assert bad['status']=='incompatible' and bad['issues']==['Unavailable fixed choice: Loader / model']
        g=graph();g['2']['class_type']='NotInstalled';assert inspect_graph(g,get)['issues']==['Missing node class: NotInstalled']
        assert all(p.startswith('/object_info/') for p in log)
    finally:server.shutdown();server.server_close();t.join(3)
    assert inspect_graph(graph(),get)['status']=='unverified'


def test_combo_and_bounds():
    g={'1':{'class_type':'Model','inputs':{'model':'absent'}}}
    info={'Model':{'input':{'optional':{'model':['COMBO',{'options':['present']}]}}}}
    assert inspect_graph(g,lambda *args:info)['status']=='incompatible'
    assert inspect_graph(g,lambda *args:None)['status']=='unverified'
