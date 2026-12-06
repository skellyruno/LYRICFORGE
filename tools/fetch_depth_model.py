"""Explicit, hash-pinned installation; no automatic runtime download."""
import sys,argparse,urllib.request,hashlib,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio_scene_depth import NAME,URL,SHA256,SIZE,verify
def install(folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    try:verify(folder);print('Reused verified depth model',flush=True)
    except RuntimeError:
        tmp=folder/(NAME+'.partial');tmp.unlink(missing_ok=True)
        try:
            h=hashlib.sha256();count=0
            request=urllib.request.Request(URL,headers={'User-Agent':'SkellMotion-DepthPack/1.0','Accept-Encoding':'identity'})
            with urllib.request.urlopen(request,timeout=90) as r,tmp.open('xb') as f:
                while chunk:=r.read(1024*1024):
                    count+=len(chunk)
                    if count>SIZE:raise RuntimeError('Depth download exceeded expected bytes')
                    h.update(chunk);f.write(chunk)
            if count!=SIZE or h.hexdigest()!=SHA256:raise RuntimeError(f'Depth download mismatch: {count} bytes, {h.hexdigest()}')
            tmp.replace(folder/NAME);verify(folder);print('Verified depth model',flush=True)
        finally:tmp.unlink(missing_ok=True)
    shutil.copyfile(Path(__file__).resolve().parents[1]/'third_party/depth_anything/LICENSE.txt',folder/'LICENSE.txt')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True,type=Path);install(p.parse_args().output)
