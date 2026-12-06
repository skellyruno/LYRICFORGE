"""Validate one immutable take without scanning unrelated project media."""
import json
from pathlib import Path
from studio_media_probe import stamp


def read_take(entry, provider, sizes, digest, check):
    entry=Path(entry)
    meta=entry/'take.json';video=entry/'media.mp4'
    if entry.is_symlink() or not entry.is_dir():
        raise ValueError('Invalid generated take storage')
    before_meta=stamp(meta);before_video=stamp(video)
    if before_meta[1]>65536:
        raise ValueError('Invalid generated take metadata')
    record=json.loads(meta.read_text(encoding='utf-8'))
    settings=record['settings'];n,w,h=(settings[k] for k in ('frames','width','height'))
    if (record['schema']!=1 or record['id']!=entry.name or type(n) is not int or
            not 24<=n<=180 or (w,h) not in sizes or digest(video)!=record['sha256']):
        raise ValueError('Generated take changed or invalid')
    check(video,n,w,h)
    if stamp(meta)!=before_meta or stamp(video)!=before_video or entry.is_symlink():
        raise ValueError('Generated take changed during inspection')
    return {'path':video,'duration':n/30,'has_video':True,'has_audio':False,'music':False,
            'keywords':[provider+' take',settings['template']],provider+'_take':{
                'settings':settings,'shot':record['shot'],'references':record['references']}}


def find_take(folder, asset_id, pattern, provider, sizes, digest, check):
    if not isinstance(asset_id,str) or not pattern.fullmatch(asset_id):
        return None
    entry=Path(folder)/asset_id
    if not entry.exists() and not entry.is_symlink():
        return None
    return read_take(entry,provider,sizes,digest,check)
