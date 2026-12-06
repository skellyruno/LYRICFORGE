"""Measure decoded AAC true peak and apply only necessary constant attenuation.
No loudness normalization, limiter changes or picture re-encoding.
"""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

TARGET = -1.0


def measure(path, cancel=lambda: None, timeout=1800):
    args=['ffmpeg','-hide_banner','-nostdin','-v','info','-xerror','-threads','2',
          '-i',str(path),'-map','0:a:0','-vn','-af',
          'loudnorm=I=-16:TP=-1:LRA=11:print_format=json','-f','null','-']
    with tempfile.TemporaryFile() as log:
        p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=log,
                           creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0) if os.name=='nt' else 0)
        try:
            end=time.monotonic()+timeout
            while p.poll() is None:
                cancel()
                if time.monotonic()>end:raise TimeoutError('Audio headroom review timed out')
                if log.tell()>2_000_000:raise RuntimeError('Excessive audio measurement diagnostics')
                time.sleep(.05)
            cancel()
            if p.returncode:raise RuntimeError('Decoded audio headroom measurement failed')
            log.seek(0);raw=log.read(2_000_000).decode('utf-8','replace')
        finally:
            if p.poll() is None:p.kill();p.wait()
    reports=re.findall(r'\{[^{}]*"input_tp"[^{}]*\}',raw,re.S)
    if len(reports)!=1:raise RuntimeError('Missing decoded audio true peak measurement')
    value=float(json.loads(reports[0])['input_tp'])
    if value==-math.inf:return None
    if not math.isfinite(value):raise RuntimeError('Invalid decoded audio true peak')
    return value


def deliver(source, target, frames, run, cancel=lambda: None):
    """Encode AAC from the immutable floating-point mix; never re-encode picture."""
    source=Path(source);target=Path(target)
    if target.exists():raise FileExistsError(target)
    before=peak=None;attenuation=0.
    with tempfile.TemporaryDirectory(prefix='headroom-',dir=target.parent) as root:
        candidate=Path(root)/'safe.mp4'
        for attempt in range(4):
            run(['-i',str(source),'-map','0:v:0','-map','0:a:0','-c:v','copy',
                 '-af',f'volume=-{attenuation}dB,atrim=end_sample={frames*1600},asetpts=N/SR/TB',
                 '-c:a','aac','-b:a','192k','-video_track_timescale','30000',
                 '-movie_timescale','48000','-movflags','+faststart',str(candidate)],cancel)
            peak=measure(candidate,cancel)
            if attempt==0:before=peak
            if peak is None and before is not None:raise RuntimeError('Peak correction produced unexpected silence')
            if peak is None or peak<=TARGET:
                from studio_atomic_publish import publish_staged
                cancel();publish_staged(candidate,target);break
            # Correct from the same original mix, with a reconstruction margin.
            attenuation=round(attenuation+max(.35,peak-TARGET+.35),3)
            if attenuation>30:raise RuntimeError('Excessive export audio peak correction')
            candidate.unlink()
        else:raise RuntimeError('Unable to verify safe decoded audio true peak')
    return {'before_dbtp':before,'after_dbtp':peak,'attenuation_db':attenuation,
            'attempts':attempt,'target_dbtp':TARGET,'picture_reencoded':False,
            'scope':'Decoded AAC true peak; constant gain only on unsafe exports. Does not repair upstream clipping.'}
