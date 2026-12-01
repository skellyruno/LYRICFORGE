"""Local, repeatable diagnostics for the optional neural relative-depth engine.
No model download, private media upload, scene edit or metric-depth claim.
"""
import argparse
import json
import math
import time
from pathlib import Path
import cv2 as cv
import numpy as np
from studio_scene_depth import RelativeDepth, TemporalDepth, normalize


def audit(path, model, *, start=0., frames=30, fast_preview=False):
    if not math.isfinite(start) or start<0 or type(frames) is not int or not 2<=frames<=120:raise ValueError('Invalid depth audit window')
    if type(fast_preview) is not bool:raise ValueError('Invalid preview setting')
    cap=cv.VideoCapture(str(path))
    if not cap.isOpened():cap.release();raise ValueError('Cannot open depth audit footage')
    try:
        fps=float(cap.get(cv.CAP_PROP_FPS))
        if not math.isfinite(fps) or not 1<=fps<=120:raise ValueError('Invalid footage frame rate')
        first=round(start*fps);cap.set(cv.CAP_PROP_POS_FRAMES,first)
        if round(cap.get(cv.CAP_PROP_POS_FRAMES))!=first:raise ValueError('Cannot seek audit start')
        lock=TemporalDepth(model,lock_scale=True);rows=[];previous=None;tiles=[]
        for i in range(frames):
            ok,f=cap.read()
            if not ok or round(cap.get(cv.CAP_PROP_POS_FRAMES))!=first+i+1:raise ValueError('Incomplete audit footage')
            h,w=f.shape[:2];s=min(1.,320/max(h,w));f=cv.resize(f,(max(14,round(w*s)),max(14,round(h*s))),interpolation=cv.INTER_AREA)
            row=dict(frame=first+i,seconds=(first+i)/fps,status='initial')
            t=time.perf_counter();had_history=lock.previous is not None
            try:
                d,info=lock.update(f)
                row.update(info)
                row['status']='cut' if info['cut'] else 'locked' if had_history else 'initial'
            except (ValueError,RuntimeError) as exc:
                # Diagnostic restart is not permission to render through a failed lock.
                row.update(status='rejected',reason=str(exc));lock.reset();d=None
            row['lock_ms']=(time.perf_counter()-t)*1000
            if fast_preview:
                t=time.perf_counter();raw,meta=model.preview_infer(f);row['preview_ms']=(time.perf_counter()-t)*1000;row.update(meta)
                if i==0 or i==frames-1 or row['status']=='rejected':
                    preview=normalize(raw);full=normalize(model.infer(f));row['preview_mean_abs_difference']=float(np.mean(abs(preview-full)))
                    if len(tiles)<8:
                        def color(a):return cv.applyColorMap(np.rint(a*255).astype(np.uint8),cv.COLORMAP_TURBO)
                        tile=np.hstack((f,color(full),color(preview)));cv.putText(tile,f"{first+i} | {row['status']} | preview {meta['input_long_side']}",(5,15),cv.FONT_HERSHEY_SIMPLEX,.40,(255,255,255),1,cv.LINE_AA);tiles.append(tile)
            rows.append(row)
        counts={k:sum(r['status']==k for r in rows) for k in ('initial','locked','cut','rejected')}
        return dict(scope='Relative-depth diagnostic, not geometry accuracy or export validation',fps=fps,first_frame=first,frames=frames,counts=counts,rows=rows),tiles
    finally:cap.release()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('video');p.add_argument('--model-dir',required=True);p.add_argument('--start',type=float,default=0.);p.add_argument('--frames',type=int,default=30);p.add_argument('--report',required=True);p.add_argument('--sheet');p.add_argument('--fast-preview',action='store_true');a=p.parse_args()
    report_path=Path(a.report);sheet_path=Path(a.sheet) if a.sheet else None
    if report_path.exists() or sheet_path is not None and sheet_path.exists():raise FileExistsError('Choose new output files')
    if sheet_path is not None and (not a.fast_preview or sheet_path.suffix.lower() not in ('.jpg','.png')):raise ValueError('Sheet needs --fast-preview and a JPG or PNG output')
    cv.setNumThreads(1);result,tiles=audit(a.video,RelativeDepth(a.model_dir),start=a.start,frames=a.frames,fast_preview=a.fast_preview)
    with report_path.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2)
    if sheet_path is not None and tiles:
        if not cv.imwrite(str(sheet_path),np.vstack(tiles)):raise RuntimeError('Cannot write diagnostic sheet')
    print(json.dumps(result['counts']))

if __name__=='__main__':main()
