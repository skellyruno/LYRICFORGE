"""Strict 2D camera compensation for an explicitly placed participant.
The tracked region must describe the same local environment as the contact path.
This is not a 3D camera solve or automatic ground recognition.
"""
import math
import numpy as np
from studio_mv_participant import motion_at


def tracked_motion(path,start,n,fps,region,keys,anchor,*,cancel=lambda:None,tracker=None):
    if type(start) is not int or start<0 or type(n) is not int or n<6 or fps not in (24,25,30):raise ValueError('Invalid participant tracking clock')
    if len(region)!=4 or not all(math.isfinite(v) for v in region):raise ValueError('Invalid participant tracking region')
    x,y,w,h=region
    if min(x,y)<0 or min(w,h)<.10 or x+w>1 or y+h>1:raise ValueError('Invalid participant tracking region')
    def within(a):return len(a)==2 and all(math.isfinite(v) for v in a) and x<=a[0]<=x+w and y<=a[1]<=y+h
    if not within(anchor):raise ValueError('Depth anchor must be inside participant tracking region')
    positions=[motion_at(keys,i) for i in range(n)]
    if keys[0][0]!=0 or keys[-1][0]!=n-1 or any(not within(p[:2]) for p in positions):raise ValueError('Contact motion must stay inside participant tracking region')
    if tracker is None:
        from studio_planar_track import track as tracker
    report=tracker(path,start/fps,n/fps,region,mode='similarity',recover=False,cancel=cancel)
    rows=report['frames']
    if len(rows)!=n or report['source_first_frame']!=start or abs(report['fps']-fps)>.001:raise ValueError('Participant track clock mismatch')
    out=[]
    for i,(row,pos) in enumerate(zip(rows,positions)):
        cancel();m=np.asarray(row['matrix'],np.float64)
        if row['frame']!=i or not row.get('visible') or m.shape!=(2,3) or not np.isfinite(m).all() or not .65<=row['confidence']<=1 or not 0<=row['error_px']<=1.5:raise ValueError('Unreliable participant camera track')
        det=float(np.linalg.det(m[:,:2]))
        if not .65**2<=det<=1.5**2:raise ValueError('Unstable participant camera scale')
        scale=math.sqrt(det);p=m@np.array([pos[0],pos[1],1.]);a=m@np.array([anchor[0],anchor[1],1.]);height=pos[2]*scale
        if not (np.all((p>0)&(p<1)) and np.all((a>=0)&(a<=1)) and .05<=height<=.85):raise ValueError('Participant camera track left valid canvas')
        out.append(((float(p[0]),float(p[1]),height),a.tolist()))
    return out,{'min_track_confidence':min(r['confidence'] for r in rows),'max_track_error_px':max(r['error_px'] for r in rows)}
