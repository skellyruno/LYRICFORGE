"""Explicit install of the pinned optional research object model; no runtime fetch."""
import argparse,hashlib,os,sys,tempfile,urllib.request
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio_mv_object_memory import URL,NAME,SHA256,SIZE,verify


def fetch(root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    if root.is_symlink():raise RuntimeError('Invalid model directory')
    target=root/NAME
    if target.exists() or target.is_symlink():return verify(root)
    fd,tmp=tempfile.mkstemp(prefix='.object-',dir=root)
    try:
        count=0;digest=hashlib.sha256()
        with os.fdopen(fd,'wb') as out,urllib.request.urlopen(URL,timeout=60) as r:
            while chunk:=r.read(1024*1024):
                count+=len(chunk)
                if count>SIZE:raise RuntimeError('Object model exceeds pinned size')
                digest.update(chunk);out.write(chunk)
        if count!=SIZE or digest.hexdigest()!=SHA256:raise RuntimeError('Object model integrity mismatch')
        os.replace(tmp,target);return verify(root)
    finally:Path(tmp).unlink(missing_ok=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True);a=p.parse_args();print(fetch(a.output))
