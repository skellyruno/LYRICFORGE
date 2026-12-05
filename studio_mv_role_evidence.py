"""Optional neural person-presence evidence for source ranking, not identity or action recognition."""
import math
import subprocess
import numpy as np

W,H=320,180


def classify(frame,probability):
    a=np.asarray(probability,dtype=np.float32)
    if a.shape!=frame.shape[:2] or not np.isfinite(a).all() or a.min()<0 or a.max()>1:raise ValueError('Invalid person probability')
    gray=frame.astype(np.float32).mean(2)
    if np.percentile(gray,99)<30 or gray.std()<5:return 'uncertain'
    coverage=float(np.mean(a>=.80))
    if coverage>=.035:return 'person_candidate'
    if float(np.mean(a>=.35))<=.005:return 'not_detected'
    return 'uncertain'


def summarize(rows):
    counts={k:rows.count(k) for k in ('person_candidate','not_detected','uncertain')}
    n=len(rows);known=n-counts['uncertain'];label='unknown'
    if known>=3 and known>=n*.60:
        if counts['person_candidate']/known>=.70:label='person_candidate'
        elif counts['not_detected']/known>=.70:label='not_detected'
    return {'samples':n,**counts,'source_role':label,'scope':'person presence only; no action, identity or location recognition'}


def observe(path,seconds,model,*,cancel=lambda:None):
    seconds=min(480.,max(0.,float(seconds)))
    if not seconds:return summarize([])
    step=max(1,math.ceil(seconds/48));cancel()
    result=subprocess.run(['ffmpeg','-v','error','-nostdin','-threads','2','-i',str(path),'-an','-t',str(seconds),'-vf',f'fps=1/{step},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,format=bgr24','-frames:v','48','-threads','1','-f','rawvideo','pipe:1'],capture_output=True,timeout=90)
    if result.returncode or len(result.stdout)%(W*H*3):raise RuntimeError('Person evidence decode failed')
    rows=[]
    for frame in np.frombuffer(result.stdout,np.uint8).reshape(-1,H,W,3):
        cancel();rows.append(classify(frame,model.probability(frame)))
    return summarize(rows)
