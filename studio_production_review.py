"""Local production QC and phrase-anchored cues. No uploads or paid providers."""
import argparse
import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def phrase_cues(words, phrase, *, fps=30, nth=1, edge='start', offset=0):
    """Resolve an authored phrase against timed words (seconds), never guess missing cues."""
    def tokens(text):
        return re.findall(r"[^\W_]+(?:'[^\W_]+)*", text.casefold().replace('’', "'"), re.UNICODE)
    if fps not in (24,30,60) or type(nth) is not int or nth<1 or edge not in ('start','end') or type(offset) is not int:
        raise ValueError('Invalid cue settings')
    target=tokens(phrase); flattened=[]; previous=0.
    if not target or len(words)>20000: raise ValueError('Invalid phrase or word count')
    for w in words:
        a,b=w['start'],w['end']
        if type(a) not in (int,float) or type(b) not in (int,float) or not math.isfinite(a) or not math.isfinite(b) or not previous<=a<=b:
            raise ValueError('Invalid word timing')
        previous=a
        flattened.extend((t,a,b) for t in tokens(w['text']))
    matches=[i for i in range(len(flattened)-len(target)+1) if [w[0] for w in flattened[i:i+len(target)]]==target]
    if len(matches)<nth: raise ValueError('Phrase occurrence not found')
    i=matches[nth-1]; t=flattened[i][1] if edge=='start' else flattened[i+len(target)-1][2]
    return max(0,math.floor(t*fps+.5)+offset)


def _runs(mask, minimum, fps, coverage, *, end_extra=0):
    edges=np.flatnonzero(np.diff(np.r_[False,mask,False].astype(np.int8)))
    ranges=[]
    for a,b in edges.reshape(-1,2):
        start=int(a)/fps; end=min(coverage,(int(b)+end_extra)/fps)
        if end-start>=minimum-1e-9:ranges.append([round(start,3),round(end,3)])
    return ranges


def picture_metrics(frames, fps=8, *, duration=None):
    """Sampled heuristics: detect black gaps, whole-frame freezes and strong cuts."""
    x=np.asarray(frames)
    if x.dtype!=np.uint8 or x.ndim!=4 or x.shape[-1]!=3 or not len(x) or min(x.shape[1:3])<1 or type(fps) is not int or not 1<=fps<=30:
        raise ValueError('Expected sampled RGB frames')
    if duration is not None and (type(duration) not in (int,float) or not math.isfinite(duration) or duration<=0):
        raise ValueError('Invalid sampled picture duration')
    coverage=min(len(x)/fps,duration) if duration is not None else len(x)/fps
    # Per-tile max of mean RGB change: a moving small subject is not a freeze.
    h,w=x.shape[1:3]; gy,gx=min(4,h),min(4,w)
    ys=np.linspace(0,h,gy+1,dtype=int); xs=np.linspace(0,w,gx+1,dtype=int)
    motion=[]; black=[]; cuts=[]
    for start in range(0,len(x),256):
        end=min(len(x),start+256); block=x[start:end]
        black.extend(np.percentile(block.max(axis=-1),95,axis=(1,2))<12)
        if end<=1: continue
        delta=np.abs(np.diff(x[max(0,start-1):end].astype(np.int16),axis=0))
        tiles=[delta[:,ya:yb,xa:xb].mean(axis=(1,2,3)) for ya,yb in zip(ys[:-1],ys[1:]) for xa,xb in zip(xs[:-1],xs[1:])]
        motion.extend(np.max(tiles,axis=0))
        cuts.extend(np.flatnonzero(delta.mean(axis=(1,2,3))>40)+max(1,start))
    movement=np.asarray(motion)
    return {'sample_fps':fps,'samples':len(x),'black_ranges':_runs(black,.5,fps,coverage),
            'still_ranges':_runs(movement<.7,3.,fps,coverage,end_extra=1),
            'cut_candidates':[round(int(i)/fps,3) for i in cuts if int(i)/fps<coverage],
            'notice':'Heuristic flags; intentional dark shots and holds require visual review.'}


def review(video, sheet, *, allow_silent=False):
    """Decode bounded samples, measure actual streams and save a labeled review sheet."""
    video=Path(video).resolve(strict=True); sheet=Path(sheet)
    if sheet.exists(): raise FileExistsError(sheet)
    meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(video)],timeout=20))
    v=next((s for s in meta['streams'] if s['codec_type']=='video'),None)
    if v is None: raise ValueError('No video stream')
    duration=float(v.get('duration',meta['format']['duration']))
    if not math.isfinite(duration) or not 0<duration<=1800: raise ValueError('Video outside review budget')
    # Pad rather than stretch, sample at 8 fps; 64x36 keeps memory under 100 MiB.
    raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-threads','1','-i',str(video),'-an','-vf','fps=8,scale=64:36:force_original_aspect_ratio=decrease,pad=64:36:(ow-iw)/2:(oh-ih)/2','-f','rawvideo','-pix_fmt','rgb24','-'],timeout=120)
    frames=np.frombuffer(raw,np.uint8).reshape(-1,36,64,3)
    report=picture_metrics(frames,duration=duration); report.update(duration=duration,width=v['width'],height=v['height'],audio_present=any(s['codec_type']=='audio' for s in meta['streams']))
    report['errors']=[] if report['audio_present'] or allow_silent else ['Missing audio stream']
    if report['audio_present']:
        audio=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-i',str(video),'-map','0:a:0','-vn','-t',str(duration),'-ac','1','-ar','8000','-f','f32le','-'],timeout=90)
        samples=np.frombuffer(audio,dtype='<f4')
        if not len(samples) or not np.isfinite(samples).all(): report['errors'].append('Audio missing or invalid after decoding')
        else:
            rms=float(np.sqrt(np.mean(samples.astype(np.float64)**2)))
            report['mono_rms_dbfs']=round(20*math.log10(max(rms,1e-10)),2)
            if not allow_silent and rms<1e-5: report['errors'].append('Decoded mono audio is effectively silent; check channel cancellation')
    # Uniform coverage plus up to eight candidate cuts, using actual decoded frames.
    times=sorted(set([round(duration*(i+.5)/8,3) for i in range(8)]+[min(duration-.05,t+.15) for t in report['cut_candidates'][:8]]))
    thumbs=[]
    for t in times:
        data=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',str(max(0,t)),'-i',str(video),'-frames:v','1','-vf','scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2','-f','rawvideo','-pix_fmt','rgb24','-'],timeout=20)
        if len(data)==320*180*3: thumbs.append((t,Image.frombytes('RGB',(320,180),data)))
    if not thumbs: raise ValueError('No review frames decoded')
    cols=min(4,len(thumbs)); image=Image.new('RGB',(cols*320,math.ceil(len(thumbs)/cols)*202),(20,20,20)); draw=ImageDraw.Draw(image)
    for i,(t,img) in enumerate(thumbs):
        x,y=(i%cols)*320,(i//cols)*202;image.paste(img,(x,y));draw.text((x+8,y+183),f'{t:07.3f}s',fill='white')
    with sheet.open('xb') as f: image.save(f,format='PNG')
    report['sheet_times']=[t for t,_ in thumbs]
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('video',type=Path);p.add_argument('sheet',type=Path);p.add_argument('--allow-silent',action='store_true');a=p.parse_args()
    report=review(a.video,a.sheet,allow_silent=a.allow_silent);print(json.dumps(report,indent=2));return int(bool(report['errors']))


if __name__=='__main__': raise SystemExit(main())
