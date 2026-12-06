"""Opt-in native After Dark R06. Same authored clock; one final encode.
Use the exact original camera recording; not a generic automatic edit.
"""
import argparse, collections, hashlib, json, subprocess as sp, tempfile
from pathlib import Path
import cv2 as cv
import numpy as np
import render_native as n

AUDIO_HASH='d6ed38be21cb5e1abbbc75bddea97b086aad277f9b5e08a5f6c068270a316745'
LUT=np.rint(np.interp(np.arange(256),[0,2,4,8,16,32,64,128,192,255],[0,14,32,53,79,111,154,200,230,255])).astype(np.uint8)

def grade(raw):
    # Lift the subject without amplifying the very darkest sensor noise.
    ycc=cv.cvtColor(raw,cv.COLOR_BGR2YCrCb);y=ycc[:,:,0].copy()
    l=cv.LUT(y,LUT)
    for k in (1,2):
        c=ycc[:,:,k].astype(np.float32)-128
        strength=np.clip(y.astype(np.float32)/26,.12,1)*.57
        ycc[:,:,k]=np.rint(128+c*strength).clip(0,255).astype(np.uint8)
    ycc[:,:,0]=l
    out=cv.cvtColor(ycc,cv.COLOR_YCrCb2BGR);out[:,:,1]=cv.add(out[:,:,1],2)
    return out

def audio_hash(path):
    p=sp.run(['ffmpeg','-nostdin','-v','error','-i',str(path),'-t','59.4','-map','0:a:0','-c:a','pcm_s16le','-f','s16le','pipe:1'],capture_output=True,check=True)
    return hashlib.sha256(p.stdout).hexdigest()

def preflight(path):
    p=sp.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height,duration','-of','json',str(path)],capture_output=True,check=True)
    s=json.loads(p.stdout)['streams'][0]
    if (s['width'],s['height'])!=(n.W,n.H) or float(s['duration'])<n.N/n.FPS:raise ValueError('Source does not cover native 59.5-second edit')
    if audio_hash(path)!=AUDIO_HASH:raise ValueError('Source does not match authored performance clock')

def write_all(stream,data):
    b=memoryview(data)
    while b:
        k=stream.write(b)
        if not k:raise IOError('short encoder write')
        b=b[k:]

def render(source,logo,output,color='white'):
    cv.setNumThreads(1);output=Path(output)
    if output.exists():raise FileExistsError(output)
    preflight(source);alpha=n.logo_alpha(logo);title=n.title_asset();ink=(235,238,232) if color=='white' else (112,191,110)
    history=collections.deque(maxlen=17)
    with tempfile.TemporaryDirectory(prefix='motion-r06-',dir=output.parent) as tmp:
        temp=Path(tmp)/'picture.mp4'; final=Path(tmp)/'final.mp4'
        with open(Path(tmp)/'decode.log','w+b') as dl,open(Path(tmp)/'encode.log','w+b') as el:
            d=sp.Popen(['ffmpeg','-nostdin','-v','error','-xerror','-threads','2','-i',str(source),'-an','-vf','fps=24,hqdn3d=1.8:4.6:2.7:5.7,format=bgr24','-filter_threads','1','-frames:v',str(n.N),'-f','rawvideo','pipe:1'],stdout=sp.PIPE,stderr=dl,bufsize=0)
            e=sp.Popen(['ffmpeg','-nostdin','-v','error','-f','rawvideo','-pix_fmt','bgr24','-s','1920x1080','-r','24','-i','pipe:0','-an','-c:v','libx264','-threads','3','-preset','fast','-crf','16','-pix_fmt','yuv420p',str(temp)],stdin=sp.PIPE,stderr=el,bufsize=0)
            try:
                for i in range(n.N):
                    f=grade(n.read(d.stdout,n.W*n.H*3));history.append(f.copy());result=n.frame_edit(f,history[0],i/n.FPS,alpha,title,ink)
                    write_all(e.stdin,result.tobytes())
                    if i%240==0:print(i,flush=True)
                e.stdin.close();d.stdout.close()
                if e.wait() or d.wait():raise RuntimeError('codec failed')
            except Exception as exc:
                for p in (d,e):
                    if p.poll() is None:p.kill()
                    p.wait()
                dl.seek(0);el.seek(0);raise RuntimeError(f'{exc}; decoder: {dl.read().decode(errors="replace")}; encoder: {el.read().decode(errors="replace")}') from exc
            finally:
                for p in (d,e):
                    if p.poll() is None:p.kill();p.wait()
        sp.run(['ffmpeg','-nostdin','-v','error','-i',str(temp),'-i',str(source),'-map','0:v:0','-map','1:a:0','-c','copy','-t','59.5','-movflags','+faststart',str(final)],check=True)
        if audio_hash(final)!=AUDIO_HASH:raise RuntimeError('audio differs')
        check=sp.run(['ffprobe','-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=nb_read_frames,width,height','-of','json',str(final)],capture_output=True,check=True)
        s=json.loads(check.stdout)['streams'][0]
        if int(s['nb_read_frames'])!=n.N or (s['width'],s['height'])!=(n.W,n.H):raise RuntimeError('output frame mismatch')
        sp.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(final),'-map','0:v:0','-f','null','-'],check=True)
        # Fail rather than overwrite a previously approved output.
        output.hardlink_to(final)
    print(json.dumps({'frames':n.N,'resolution':[n.W,n.H],'audio_hash':AUDIO_HASH,'sha256':hashlib.file_digest(output.open('rb'),'sha256').hexdigest()}),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('logo');p.add_argument('output');p.add_argument('--intro-color',choices=['white','green'],default='white');a=p.parse_args();render(a.source,a.logo,a.output,a.intro_color)
