"""Correct late apparition and color accents on the verified native R05 candidate.
No cut/clock changes. Input is the original native R05 candidate, not R04.
"""
import collections,subprocess as sp,sys,json,hashlib
from pathlib import Path
import cv2 as cv
import numpy as np
from render_native import W,H,FPS,N,read,envelope,ghost

def patch(source,output):
    cv.setNumThreads(1);output=Path(output);temp=output.with_suffix('.silent.mp4')
    if output.exists() or temp.exists():raise FileExistsError(output)
    d=sp.Popen(['ffmpeg','-nostdin','-v','error','-threads','2','-i',str(source),'-an','-vf','format=bgr24','-filter_threads','1','-frames:v',str(N),'-f','rawvideo','pipe:1'],stdout=sp.PIPE,bufsize=0)
    e=sp.Popen(['ffmpeg','-nostdin','-v','error','-f','rawvideo','-pix_fmt','bgr24','-s','1920x1080','-r','24','-i','pipe:0','-an','-c:v','libx264','-threads','3','-preset','veryfast','-crf','17','-pix_fmt','yuv420p',str(temp)],stdin=sp.PIPE,bufsize=0)
    history=collections.deque(maxlen=17);changed=0
    try:
        for i in range(N):
            f=read(d.stdout,W*H*3);t=i/FPS
            if t>=51.7 and t<53.5:history.append(f.copy())
            q=0
            for a,b,c in [(3.15,4.95,(1.09,1.07,.91)),(13.9,15.45,(1.08,1.11,.90)),(49.6,51.3,(.94,1.15,.91))]:
                q=envelope(t,a,b,.25)
                if q:
                    f=cv.multiply(f,tuple(float(1+(v-1)*q) for v in c)+(1.,));changed+=1
            if 52.55<t<53.45 and len(history)==17:
                f=ghost(f,history[0],t,52.55,53.45,.34,-.167);changed+=1
            e.stdin.write(f.tobytes())
            if i%240==0:print(i,flush=True)
        e.stdin.close()
        if e.wait():raise RuntimeError('encode failed')
        d.stdout.close()
        if d.wait():raise RuntimeError('decode failed')
        sp.run(['ffmpeg','-nostdin','-v','error','-i',str(temp),'-i',str(source),'-map','0:v:0','-map','1:a:0','-c','copy','-t','59.5','-movflags','+faststart',str(output)],check=True)
    finally:
        for p in (d,e):
            if p.poll() is None:p.kill();p.wait()
        temp.unlink(missing_ok=True)
    print(json.dumps({'frames':N,'changed_frame_events':changed,'sha256':hashlib.file_digest(output.open('rb'),'sha256').hexdigest()}),flush=True)
if __name__=='__main__':patch(*sys.argv[1:])
