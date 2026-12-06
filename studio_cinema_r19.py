"""Opt-in R19 cinema tools: bounded native temporal export and audio event maps.
No changes to saved scene schemas, existing takes or ordinary preview/export.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import time

import numpy as np


def audio_map(samples, rate=16000):
    """Mix or isolated-stem spectral bands, 100 Hz clock; no instrument claims."""
    x = np.asarray(samples, dtype=np.float32)
    if type(rate) is not int or rate != 16000 or x.ndim != 1 or not 0 < len(x) <= rate*180 or not np.isfinite(x).all() or np.max(np.abs(x)) > 16:
        raise ValueError('Expected finite mono 16 kHz audio, up to 180 seconds')
    hop, win = 160, 640
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(x, (win//2, win//2)), win)[::hop][:math.ceil(len(x)/hop)]
    bands = {'low': (1, 10), 'mid': (10, 80), 'high': (80, 321)}
    energies = {k: [] for k in ('rms', *bands)}
    for start in range(0, len(frames), 512):
        f = frames[start:start+512]
        mag = np.abs(np.fft.rfft(f*np.hanning(win), axis=1))**2
        energies['rms'].extend(np.sqrt(np.mean(f*f, axis=1)))
        for k, (a,b) in bands.items():
            energies[k].extend(np.sqrt(mag[:,a:b].sum(axis=1))/win)
    envelopes, onsets = {}, {}
    for k, e in energies.items():
        e = np.asarray(e, dtype=np.float64)
        scale = max(float(np.percentile(e, 99)), 1e-5)
        env = np.clip(e/scale, 0, 1)
        smooth = np.empty_like(env); previous = 0.
        for i,v in enumerate(env):
            alpha = math.exp(-.01/(.015 if v > previous else .12))
            previous = alpha*previous+(1-alpha)*v; smooth[i] = previous
        envelopes[k] = np.round(smooth, 5).tolist()
        flux = np.maximum(np.diff(np.log1p(e/scale*8), prepend=0.), 0)
        threshold = max(.045, float(np.median(flux)+3*np.median(np.abs(flux-np.median(flux)))))
        peaks = []
        for i,v in enumerate(flux):
            if v >= threshold and v == max(flux[max(0,i-3):i+4]):
                if peaks and i-peaks[-1][0] < 8:
                    if v > peaks[-1][1]: peaks[-1] = (i,v)
                else: peaks.append((i,v))
        peak = max(float(np.percentile(flux,99)), threshold)
        onsets[k] = [[i/100, round(min(1.,float(v/peak)),5)] for i,v in peaks]
    return {'version':1,'fps':100,'duration':len(x)/rate,'envelopes':envelopes,'onsets':onsets,
            'notice':'Spectral activity, not confirmed instrument identity.'}


def shutter_times(frame, fps, duration, samples, shutter):
    if type(frame) is not int or frame < 0 or type(fps) is not int or fps not in (24,30,60) or not math.isfinite(duration) or duration <= 0 or frame/fps >= duration or type(samples) is not int or samples not in (1,2,4,8) or not math.isfinite(shutter) or not 0 <= shutter <= 1:
        raise ValueError('Invalid temporal clock')
    return tuple(max(0.,min(duration,(frame+shutter*((j+.5)/samples-.5))/fps)) for j in range(samples))


# R18 shader applies gamma 1/2.2 after tone mapping; undo that exact curve.
_v = np.arange(256, dtype=np.float32)/255
_LUT = _v**2.2


def blend(frames):
    if not frames or any(f.dtype != np.uint8 or f.shape != frames[0].shape for f in frames):
        raise ValueError('Expected matching RGB24 frames')
    if len(frames)==1 or all(np.array_equal(frames[0],f) for f in frames[1:]):
        return frames[0].copy()
    total = np.zeros(frames[0].shape, dtype=np.float32)
    for f in frames: total += _LUT[f]
    total /= len(frames)
    encoded = total**(1/2.2)
    return np.rint(np.clip(encoded,0,1)*255).astype(np.uint8)


def native_export(scene, output, backend, *, width=640, height=360, fps=60, samples=4, shutter=.5, timeout=600, values_at=None):
    """R18 editable stage, sampled at sub-frame times, fixed sampling only.
    Chunked raw frames streamed to encoder, strict clocks, no overwrite.
    """
    import studio_stage_scene as stage
    import studio_scene_kit as kit
    stage.validate(scene)
    if (width,height) not in kit.FORMATS or fps not in (24,30,60) or type(fps) is not int or not 0 < timeout <= 600:
        raise ValueError('Invalid export format')
    duration = scene['frames']/scene['fps']; count = round(duration*fps)
    shutter_times(0,fps,duration,samples,shutter)
    size = width*height*3
    if count*width*height > kit.MAX_PIXELS or count*width*height*samples > 4*kit.MAX_PIXELS:
        raise ValueError('Cinema export exceeds output or sample-pixel budget')
    output=Path(output); backend=Path(backend).resolve(strict=True)
    if output.exists() or output.is_symlink(): raise FileExistsError(output)
    if not stage.supported(backend): raise ValueError('R18 native backend required')
    output.parent.mkdir(parents=True,exist_ok=True)
    deadline=time.monotonic()+timeout
    def remaining():
        value=deadline-time.monotonic()
        if value <= 0: raise TimeoutError('Cinema render deadline')
        return value
    # Each render invocation emits at most 64 MiB, except one UHD sample group.
    chunk=max(1,min(1800//samples,64*1024**2//(size*samples)))
    with tempfile.TemporaryDirectory(prefix='.cinema-',dir=output.parent) as temp:
        root=Path(temp); video=root/'take.mp4'
        with (root/'encoder.log').open('w+b') as log, ThreadPoolExecutor(max_workers=1) as writer:
            encoder=subprocess.Popen(['ffmpeg','-v','error','-nostdin','-f','rawvideo','-pixel_format','rgb24','-video_size',f'{width}x{height}','-framerate',str(fps),'-i','-','-an','-c:v','libx264','-threads','1','-preset','fast','-crf','17','-pix_fmt','yuv420p','-movflags','+faststart',str(video)],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=log)
            try:
                for start in range(0,count,chunk):
                    end=min(count,start+chunk)
                    times=[t for f in range(start,end) for t in shutter_times(f,fps,duration,samples,shutter)]
                    payload=b''.join(struct.pack('=109f',*(stage.time_values(scene,t) if values_at is None else values_at(t))) for t in times)
                    result=subprocess.run([str(backend),str(kit.ROOT/'stage.frag'),str(width),str(height),str(len(times)),'stage-v1'],input=payload,capture_output=True,timeout=remaining(),check=True)
                    if len(result.stdout)!=len(times)*size: raise RuntimeError('Native frame size mismatch')
                    frames=np.frombuffer(result.stdout,dtype=np.uint8).reshape(-1,height,width,3)
                    for i in range(0,len(frames),samples):
                        data=blend(list(frames[i:i+samples])).tobytes()
                        if writer.submit(encoder.stdin.write,data).result(timeout=remaining())!=size:
                            raise RuntimeError('Incomplete encoder write')
                writer.submit(encoder.stdin.close).result(timeout=remaining())
                if encoder.wait(timeout=remaining()):
                    log.seek(0); raise RuntimeError('Cinema encoder failed: '+log.read(2000).decode(errors='replace'))
            finally:
                if encoder.poll() is None: encoder.kill(); encoder.wait()
                if not encoder.stdin.closed: encoder.stdin.close()
        info=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=width,height,nb_read_frames,avg_frame_rate,duration','-of','json',str(video)],timeout=remaining()))['streams'][0]
        if (info['width'],info['height'],int(info['nb_read_frames']),info['avg_frame_rate'])!=(width,height,count,f'{fps}/1') or abs(float(info['duration'])-count/fps)>.001:
            raise RuntimeError('Cinema export clock mismatch')
        os.link(video,output)
    return {'frames':count,'fps':fps,'width':width,'height':height,'samples':samples,'shutter':shutter}


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('audio'); a.add_argument('input',type=Path); a.add_argument('output',type=Path)
    r=sub.add_parser('render'); r.add_argument('scene',type=Path); r.add_argument('output',type=Path); r.add_argument('--backend',type=Path,required=True); r.add_argument('--size',default='640x360'); r.add_argument('--fps',type=int,default=60); r.add_argument('--samples',type=int,default=4); r.add_argument('--shutter',type=float,default=.5)
    args=p.parse_args()
    if args.command=='audio':
        raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-i',str(args.input.resolve(strict=True)),'-t','180','-map','0:a:0','-vn','-ac','1','-ar','16000','-f','f32le','-'],timeout=60)
        data=audio_map(np.frombuffer(raw,dtype='<f4'))
        with args.output.open('x',encoding='utf-8') as f: json.dump(data,f,separators=(',',':'))
    else:
        w,h=map(int,args.size.split('x')); print(json.dumps(native_export(json.loads(args.scene.read_text(encoding='utf-8')),args.output,args.backend,width=w,height=h,fps=args.fps,samples=args.samples,shutter=args.shutter)))


if __name__=='__main__': main()
