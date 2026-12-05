"""Optional local portrait-animation provider; operator-only CLI, no new app dependencies.
Compatible with the pinned Ampixa/Pinokio single-slot API. No cloud requests.
"""
import argparse
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
import uuid
import wave
from PIL import Image, ImageOps
from studio_blender_takes import check

MAX_VIDEO = 200 * 1024 * 1024
LOCK = threading.Lock()
EMOTIONS = ('neutral','happy','sad','angry','fear','surprise','disgust','contempt')
SIZES = {'landscape':(1280,720),'portrait':(720,1280),'square':(720,720)}


def request(port, method, path, body=None, content_type='application/json', expected=200, target=None):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
    try:
        conn.request(method, path, body, {'Content-Type':content_type})
        res = conn.getresponse()
        if res.status != expected:
            raise ValueError(f'Local Talking Head returned HTTP {res.status}')
        if target is None:
            raw = res.read(65537)
            if len(raw)>65536:raise ValueError('Oversized Talking Head metadata')
            data=json.loads(raw)
            if not isinstance(data,dict):raise ValueError('Invalid Talking Head metadata')
            return data
        if res.getheader('Content-Type','').split(';')[0]!='video/mp4':raise ValueError('Expected Talking Head MP4')
        total=0;deadline=time.monotonic()+120
        with target.open('xb') as f:
            while True:
                if time.monotonic()>deadline:raise TimeoutError('Talking Head download timed out')
                part=res.read(1024*1024)
                if not part:break
                total+=len(part)
                if total>MAX_VIDEO:raise ValueError('Talking Head video exceeds budget')
                f.write(part)
        if not total:raise ValueError('Empty Talking Head result')
    finally:conn.close()


def inputs(face,audio,frames):
    face,audio=Path(face),Path(audio)
    if type(frames) is not int or not 24<=frames<=180:raise ValueError('Shot must be 24–180 frames')
    if not 0<face.stat().st_size<=10*1024*1024 or not 0<audio.stat().st_size<=25*1024*1024:raise ValueError('Input size exceeds budget')
    with Image.open(face) as im:
        if not 128<=im.width<=4096 or not 128<=im.height<=4096 or im.width*im.height>8_000_000:raise ValueError('Unsupported portrait dimensions')
        im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((1536,1536));buf=io.BytesIO();im.save(buf,format='PNG');png=buf.getvalue()
    if len(png)>10*1024*1024:raise ValueError('Portrait exceeds upload budget')
    wav=audio.read_bytes()
    with wave.open(io.BytesIO(wav),'rb') as f:
        rate=f.getframerate();count=f.getnframes()
        if f.getnchannels() not in (1,2) or f.getsampwidth()!=2 or rate not in (16000,24000,48000) or count*30!=frames*rate or len(f.readframes(count))!=count*f.getnchannels()*2:
            raise ValueError('Supply exact shot-duration 16-bit PCM WAV (16, 24 or 48 kHz)')
    return png,wav


def render(face,audio,target,*,port,frames,layout='landscape',emotion='neutral',head_motion=1.,gestures=False,cancel=lambda:None):
    if type(port) is not int or not 1<=port<=65535 or layout not in SIZES or emotion not in EMOTIONS or type(head_motion) not in (int,float) or not 0<=head_motion<=2 or type(gestures) is not bool:raise ValueError('Invalid Talking Head configuration')
    target=Path(target).absolute()
    if target.exists() or target.is_symlink():raise FileExistsError('Refusing to overwrite a take')
    png,wav=inputs(face,audio,frames);w,h=SIZES[layout]
    if not LOCK.acquire(blocking=False):raise ValueError('Talking Head adapter busy')
    try:
        cancel();health=request(port,'GET','/api/health')
        if health.get('status')!='ok' or health.get('busy') is not False:raise ValueError('Use a dedicated idle Talking Head server')
        boundary='skell'+uuid.uuid4().hex
        fields=[]
        for name,filename,mime,data in [('face','portrait.png','image/png',png),('audio','shot.wav','audio/wav',wav),('emotion',None,None,emotion.encode()),('head_motion',None,None,str(head_motion).encode()),('gestures',None,None,b'auto' if gestures else b'')]:
            header=f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
            if filename:header+=f'; filename="{filename}"\r\nContent-Type: {mime}'
            fields.append(header.encode()+b'\r\n\r\n'+data+b'\r\n')
        body=b''.join(fields)+f'--{boundary}--\r\n'.encode()
        cancel();job=request(port,'POST','/api/jobs',body,'multipart/form-data; boundary='+boundary,expected=202)
        ident=job.get('id')
        if not isinstance(ident,str) or not re.fullmatch('[a-f0-9]{32}',ident):raise ValueError('Invalid Talking Head job identifier')
        def owned():
            state=request(port,'GET','/api/jobs/current')
            if state.get('id')!=ident:raise ValueError('Talking Head job replaced; no take published')
            return state
        deadline=time.monotonic()+900
        while True:
            cancel();state=owned();status=state.get('status')
            if status=='complete':break
            if status not in ('queued','running'):raise ValueError('Talking Head render failed')
            if time.monotonic()>deadline:raise TimeoutError('Talking Head render timed out')
            time.sleep(.25)
        with tempfile.TemporaryDirectory(prefix='.talkinghead-',dir=target.parent) as td:
            raw=Path(td)/'raw.mp4';out=Path(td)/'take.mp4'
            cancel();request(port,'GET','/api/result',target=raw)
            if owned().get('status')!='complete':raise ValueError('Talking Head result no longer complete')
            streams=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(raw)],timeout=20))['streams']
            video=[s for s in streams if s.get('codec_type')=='video']
            if len(video)!=1:raise ValueError('Expected one video stream')
            s=video[0];duration=float(s.get('duration',0))
            if not 128<=s['width']<=4096 or not 128<=s['height']<=4096 or s['width']*s['height']>8_000_000 or not frames/30-.041<=duration<=frames/30+.25 or abs(float(s.get('start_time',0)))>.034:raise ValueError('Talking Head output clock or dimensions mismatch')
            subprocess.run(['ffmpeg','-v','error','-nostdin','-threads','2','-i',str(raw),'-an','-vf',f'fps=30,scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1','-frames:v',str(frames),'-c:v','libx264','-threads','2','-crf','18','-pix_fmt','yuv420p','-video_track_timescale','30000','-movflags','+faststart',str(out)],check=True,timeout=120)
            check(out,frames,w,h);cancel();os.link(out,target)
        return {'provider':'talkinghead-local','job_id':ident,'frames':frames,'width':w,'height':h,'portrait_sha256':hashlib.sha256(png).hexdigest(),'audio_sha256':hashlib.sha256(wav).hexdigest(),'emotion':emotion,'head_motion':head_motion,'gestures':gestures,'audio_policy':'silent picture take; retain original timeline audio'}
    finally:LOCK.release()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('portrait',type=Path);p.add_argument('audio',type=Path);p.add_argument('output',type=Path);p.add_argument('--port',type=int,required=True);p.add_argument('--frames',type=int,required=True);p.add_argument('--layout',choices=SIZES,default='landscape');p.add_argument('--emotion',choices=EMOTIONS,default='neutral');p.add_argument('--head-motion',type=float,default=1.);p.add_argument('--gestures',action='store_true');a=p.parse_args()
    print(json.dumps(render(a.portrait,a.audio,a.output,port=a.port,frames=a.frames,layout=a.layout,emotion=a.emotion,head_motion=a.head_motion,gestures=a.gestures),indent=2))


if __name__=='__main__':main()
