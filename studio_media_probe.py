"""Version-keyed media metadata and common presentation-clock validation."""
from copy import deepcopy
from functools import lru_cache
from fractions import Fraction
from pathlib import Path


def stamp(path):
    p=Path(path)
    if p.is_symlink() or not p.is_file():raise ValueError('Missing media')
    s=p.stat()
    return (str(p.resolve()),s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_ino)


def cached_probe(probe, maxsize=256):
    @lru_cache(maxsize=maxsize)
    def load(key):
        path=Path(key[0]);result=probe(path)
        if stamp(path)!=key:raise ValueError('Media changed during inspection')
        return deepcopy(result)
    def inspect(path):
        key=stamp(path);result=load(key)
        if stamp(path)!=key:raise ValueError('Media changed during inspection')
        return deepcopy(result)
    inspect.cache_info=load.cache_info
    return inspect


def canonical_pts(packets,time_base,frames):
    """One presentation per 30fps frame, regardless of decode/B-frame order."""
    try:
        if type(frames) is not int or frames<1 or len(packets)!=frames:return False
        tick=Fraction(time_base)
        if not 0<tick<=Fraction(1,1000):return False
        # Integer arithmetic: timestamp tolerance is half a container tick.
        den=tick.denominator;num=tick.numerator
        pts=sorted(int(p['pts']) for p in packets)
        return pts[0]==0 and all(2*abs(t*num*30-i*den)<=num*30 for i,t in enumerate(pts))
    except (ValueError,TypeError,KeyError,ZeroDivisionError,OverflowError):return False
