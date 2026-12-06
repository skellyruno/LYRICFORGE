import hashlib
import json
import os
import re
import shutil
import subprocess
import pytest
from studio_registered_media import find_take,read_take
from studio_media_probe import canonical_pts

PATTERN=re.compile(r'blender-[a-f0-9]{16}')
SIZE={(640,360)}


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def check(path,n,w,h):
    r=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_packets','-show_entries','stream=width,height,time_base:packet=pts','-of','json',str(path)],timeout=20))
    s=r['streams'][0]
    assert len(r['streams'])==1 and (s['width'],s['height'])==(w,h) and canonical_pts(r['packets'],s['time_base'],n)


def setup(tmp_path):
    root=tmp_path/'sequence-blender';root.mkdir()
    entry=root/'blender-0123456789abcdef';entry.mkdir()
    video=entry/'media.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=640x360:r=30:d=0.8','-c:v','libx264','-threads','1','-movflags','+faststart','-video_track_timescale','30000',str(video)],check=True)
    record={'schema':1,'id':entry.name,'settings':{'template':'stage','frames':24,'width':640,'height':360},'shot':1,'references':['room'],'sha256':digest(video)}
    (entry/'take.json').write_text(json.dumps(record))
    return root,entry


def test_targeted_lookup_ignores_unrelated_broken_take(tmp_path):
    root,entry=setup(tmp_path)
    (root/'blender-ffffffffffffffff').mkdir()
    a=find_take(root,entry.name,PATTERN,'blender',SIZE,digest,check)
    assert a['duration']==.8 and a['blender_take']['references']==['room']
    assert find_take(root,'../outside',PATTERN,'blender',SIZE,digest,check) is None
    assert find_take(root,'blender-1111111111111111',PATTERN,'blender',SIZE,digest,check) is None
    (entry/'media.mp4').write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):
        find_take(root,entry.name,PATTERN,'blender',SIZE,digest,check)


def test_mutation_during_probe_fails_closed(tmp_path):
    _,entry=setup(tmp_path)
    def race(path,n,w,h):
        check(path,n,w,h)
        meta=entry/'take.json';meta.write_text(meta.read_text()+' ')
    with pytest.raises(ValueError,match='during inspection'):
        read_take(entry,'blender',SIZE,digest,race)


def test_symlink_entry_rejected(tmp_path):
    root,entry=setup(tmp_path);other=root/'blender-ffffffffffffffff'
    try:other.symlink_to(entry,target_is_directory=True)
    except OSError:pytest.skip('Symlink unavailable')
    with pytest.raises(ValueError,match='storage'):
        find_take(root,other.name,PATTERN,'blender',SIZE,digest,check)
