"""Explicit one-time acquisition of pinned optional models, with atomic verification."""
import argparse,hashlib,sys,urllib.request,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio_performer_models import MODELS,PIN,verify

def install(folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    for key,row in MODELS.items():
        path=folder/row['name']
        try:verify(folder,key);print('Reused '+path.name,flush=True)
        except RuntimeError:
            url=f"https://media.githubusercontent.com/media/opencv/opencv_zoo/{PIN}/models/{row['folder']}/{row['name']}"
            tmp=path.with_suffix('.partial')
            if tmp.exists():tmp.unlink()
            try:
                with urllib.request.urlopen(url,timeout=45) as src,tmp.open('xb') as dst:
                    h=hashlib.sha256();count=0
                    while chunk:=src.read(1024*1024):
                        count+=len(chunk)
                        if count>row['size']:raise RuntimeError('Model size exceeded manifest')
                        dst.write(chunk);h.update(chunk)
                if count!=row['size'] or h.hexdigest()!=row['sha256']:raise RuntimeError('Model hash/size mismatch')
                tmp.replace(path);verify(folder,key);print('Verified '+path.name,flush=True)
            finally:tmp.unlink(missing_ok=True)
        license=Path(__file__).resolve().parents[1]/'third_party'/'performer_zoo'/('LICENSE-'+key+'.txt')
        shutil.copyfile(license,folder/('LICENSE-'+key+'.txt'))
    print('Model pack complete',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);install(p.parse_args().output)
