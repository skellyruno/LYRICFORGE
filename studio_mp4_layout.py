"""Read top-level ISO BMFF atom order without loading media payloads."""
from pathlib import Path
import struct


def faststart(path):
    path=Path(path);total=path.stat().st_size
    with path.open('rb') as stream:
        pos=0;moov=False
        for _ in range(4096):
            if pos+8>total:return False
            stream.seek(pos);size,tag=struct.unpack('>I4s',stream.read(8));header=8
            if size==1:
                raw=stream.read(8)
                if len(raw)!=8:return False
                size=struct.unpack('>Q',raw)[0];header=16
            elif size==0:size=total-pos
            if size<header or pos+size>total:return False
            if tag==b'moov':moov=True
            if tag==b'mdat':return moov
            pos+=size
    return False
