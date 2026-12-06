"""Bounded, non-publishing preview of a procedural scene's exact sampled frame."""
import hashlib
import io
from functools import lru_cache
from pathlib import Path
import struct
import subprocess
import threading
import os
from PIL import Image
import studio_scene_kit as kit
import studio_scene_worker as worker

SIZES={'fast':(320,180),'detail':(640,360)}
_GATE=threading.Lock()


def _signature(path):
    stat=path.stat()
    return (str(path),stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)


@lru_cache(maxsize=32)
def _render(backend_sig,shader_sig,shader_hash,width,height,payload):
    raw=worker.render((backend_sig,shader_sig,shader_hash,width,height),payload)
    if raw is None:
        options={'creationflags':getattr(subprocess,'CREATE_NO_WINDOW',0)} if os.name=='nt' else {}
        try:
            result=subprocess.run([backend_sig[0],shader_sig[0],str(width),str(height),'1','0'],
                                  input=payload,capture_output=True,timeout=25,**options)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError('Scene preview timed out; try Fast preview') from exc
        if result.returncode:
            raise RuntimeError('Scene preview failed: '+result.stderr.decode(errors='replace')[-220:])
        raw=result.stdout
    if len(raw)!=width*height*3:
        raise RuntimeError('Scene preview returned an incomplete frame')
    out=io.BytesIO()
    Image.frombytes('RGB',(width,height),raw).save(out,format='PNG',compress_level=1)
    return out.getvalue()


def preview(scene,frame,quality,*,backend):
    """Render only the selected native sample; no FFmpeg, media files or timeline edits."""
    kit.validate(scene)
    if scene['schema']==3:raise ValueError('Use the live 3D Stage viewport for object previews')
    if type(frame) is not int or not 0<=frame<scene['frames']:
        raise ValueError('Frame outside scene')
    if quality not in SIZES:
        raise ValueError('Unsupported preview quality')
    width,height=SIZES[quality]
    payload=struct.pack('=6f',*kit.sample(scene,frame))
    executable=Path(backend).resolve(strict=True)
    shader=kit.ROOT/(scene['template']+'.frag')
    if not _GATE.acquire(blocking=False):
        raise RuntimeError('Scene preview busy; try again')
    try:
        before=_render.cache_info().hits
        png=_render(_signature(executable),_signature(shader),hashlib.sha256(shader.read_bytes()).digest(),width,height,payload)
        return {'png':png,'width':width,'height':height,'frame':frame,'cached':_render.cache_info().hits>before}
    finally:
        _GATE.release()
