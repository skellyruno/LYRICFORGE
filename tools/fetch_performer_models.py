"""Explicit one-time acquisition of pinned optional models, with atomic verification."""
import argparse,hashlib,sys,urllib.request,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio_performer_models import MODELS,PIN,verify

def install(folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);failed=[]
    for key,row in MODELS.items():
        path=folder/row['name']
        try:verify(folder,key);print('Reused '+path.name,flush=True)
        except RuntimeError:
            suffix=f"{PIN}/models/{row['folder']}/{row['name']}"
            urls=['https://media.githubusercontent.com/media/opencv/opencv_zoo/'+suffix,
                  'https://github.com/opencv/opencv_zoo/raw/'+suffix]
            tmp=path.with_suffix('.partial');verified=False
            for url in urls:
                tmp.unlink(missing_ok=True)
                try:
                    req=urllib.request.Request(url,headers={'User-Agent':'SkellMotion-ModelPack/1.0','Accept-Encoding':'identity'})
                    with urllib.request.urlopen(req,timeout=45) as src,tmp.open('xb') as dst:
                        h=hashlib.sha256();count=0
                        while chunk:=src.read(1024*1024):
                            count+=len(chunk)
                            if count>row['size']:raise RuntimeError('Model size exceeded manifest')
                            dst.write(chunk);h.update(chunk)
                    if count!=row['size'] or h.hexdigest()!=row['sha256']:raise RuntimeError(f"Expected {row['size']} bytes {row['sha256']}; got {count} bytes {h.hexdigest()}")
                    tmp.replace(path);verify(folder,key);print('Verified '+path.name,flush=True);verified=True;break
                except (OSError,RuntimeError) as exc:print(f"Rejected {path.name}: {exc}",flush=True)
                finally:tmp.unlink(missing_ok=True)
            if not verified:failed.append(key);continue
        license=Path(__file__).resolve().parents[1]/'third_party'/'performer_zoo'/('LICENSE-'+key+'.txt')
        shutil.copyfile(license,folder/('LICENSE-'+key+'.txt'))
    if failed:raise RuntimeError('Model pack incomplete: '+', '.join(failed))
    print('Model pack complete',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);install(p.parse_args().output)
