"""Bounded, non-mutating depth-anchor diagnostics for a selected tracked shot.

These are candidate relative-depth samples, not inferred ground planes. The
caller must review any alternative point; never silently change an anchor.
"""
from pathlib import Path
import math
import cv2 as cv
import numpy as np
from studio_mv_participant_track import tracked_motion


def anchor_evidence(depth, point):
    """Exactly the participant compositor's local patch and lighting tests."""
    h,w=depth.shape
    ax,ay=point
    if not all(math.isfinite(v) and 0<=v<=1 for v in point):raise ValueError('Invalid depth sample point')
    px,py=round(ax*(w-1)),round(ay*(h-1));r=max(2,round(min(h,w)*.018))
    patch=depth[max(0,py-r):py+r+1,max(0,px-r):px+r+1]
    lo,level,hi=np.percentile(patch,[10,50,90])
    rr=max(r,round(min(h,w)*.07));s=np.s_[max(0,py-rr):py+rr+1,max(0,px-rr):px+rr+1]
    support=int(np.count_nonzero(np.abs(depth[s]-level)<.085))
    return float(level),float(hi-lo),support


def evaluate(depths,paths,*,cancel=lambda:None):
    """Stream fresh maps once, evaluate every path on every frame. No reuse on cuts.

    paths: list of (initial normalized sample, list of tracked sample positions).
    Returns evidence for each candidate; failure is not permission to repair a pose.
    """
    if not isinstance(paths,(list,tuple)) or not 1<=len(paths)<=25:raise ValueError('Need 1–25 explicit anchor paths')
    n=len(paths[0][1])
    if not 6<=n<=360 or any(len(p)!=n for _,p in paths):raise ValueError('Invalid anchor preflight clock')
    rows=[dict(anchor=list(a),max_spread=0.,min_support=None,max_depth_step=0.,failed_frames=0,first_failure=None,spatial_failed_frames=0,temporal_warning_frames=0) for a,_ in paths]
    last=[None]*len(paths);count=0;shape=None
    for i,d in enumerate(depths):
        cancel()
        d=np.asarray(d,dtype=np.float32)
        if i>=n or d.ndim!=2 or min(d.shape)<32 or max(d.shape)>1920 or not np.isfinite(d).all() or d.min()<0 or d.max()>1 or np.ptp(d)<.12:raise ValueError('Unusable anchor preflight depth')
        if shape is not None and d.shape!=shape:raise ValueError('Anchor preflight dimensions changed')
        shape=d.shape
        for j,((_,p),row) in enumerate(zip(paths,rows)):
            level,spread,support=anchor_evidence(d,p[i]);step=0. if last[j] is None else abs(level-last[j]);last[j]=level
            row['max_spread']=max(row['max_spread'],spread);row['min_support']=support if row['min_support'] is None else min(row['min_support'],support);row['max_depth_step']=max(row['max_depth_step'],step)
            # Same hard per-frame limits as Participant, plus a conservative
            # temporal warning gate; no relaxation of existing render checks.
            spatial='ambiguous depth' if spread>.10 else 'insufficient lighting support' if support<32 else None
            if spatial:row['spatial_failed_frames']+=1
            if step>.10:row['temporal_warning_frames']+=1
            why=spatial or ('unstable relative depth' if step>.10 else None)
            if why:
                row['failed_frames']+=1
                if row['first_failure'] is None:row['first_failure']={'frame':i,'reason':why}
        count+=1
    if count!=n:raise ValueError('Incomplete anchor preflight clock')
    for row in rows:
        row['spatial_eligible']=not row['spatial_failed_frames']
        row['accepted']=not row['failed_frames']
    return rows


def preflight(path,start,n,fps,region,keys,anchor,*,alternatives=(),depth_factory=None,cancel=lambda:None):
    """Track selected region once and evaluate user-supplied nearby points.

    No candidate is committed or used automatically. Strict source seek, cut,
    clock, camera confidence and depth checks apply across the complete interval.
    """
    from studio_planar_track import track
    from studio_scene_depth import RelativeDepth,TemporalDepth
    if type(n) is not int or not 6<=n<=360:raise ValueError('Anchor preflight supports 6–360 frames')
    if not isinstance(alternatives,(tuple,list)) or len(alternatives)>24:raise ValueError('Too many candidate anchors')
    if type(start) is not int or start<0 or fps not in (24,25,30):raise ValueError('Invalid anchor preflight clock')
    if not isinstance(anchor,(tuple,list)) or len(anchor)!=2 or not all(math.isfinite(v) for v in anchor):raise ValueError('Invalid selected anchor')
    requested=tuple(anchor);points=[requested]
    for point in alternatives:
        if len(point)!=2 or not all(math.isfinite(v) for v in point) or math.dist(point,requested)>.12:raise ValueError('Candidate must remain near selected anchor')
        p=tuple(point)
        if p not in points:points.append(p)
    report=None
    def cached_track(*args,**kwargs):
        nonlocal report
        if report is None:report=track(*args,**kwargs)
        return report
    paths=[];track_stats=None
    for point in points:
        cancel()
        positions,track_stats=tracked_motion(path,start,n,fps,region,keys,point,cancel=cancel,tracker=cached_track)
        paths.append((point,[p[1] for p in positions]))
    depth=TemporalDepth(depth_factory() if depth_factory else RelativeDepth());cap=cv.VideoCapture(str(Path(path)))
    try:
        if not cap.isOpened() or not cap.set(cv.CAP_PROP_POS_FRAMES,start) or int(round(cap.get(cv.CAP_PROP_POS_FRAMES)))!=start:raise ValueError('Cannot seek preflight source')
        def maps():
            for j in range(n):
                cancel();ok,frame=cap.read()
                if not ok or int(round(cap.get(cv.CAP_PROP_POS_FRAMES)))!=start+j+1:raise ValueError('Incomplete preflight footage')
                d,info=depth.update(frame)
                if info['cut']:raise ValueError('Anchor preflight contains a cut')
                yield d
        rows=evaluate(maps(),paths,cancel=cancel)
    finally:cap.release()
    for r in rows:r['distance']=math.dist(r['anchor'],requested)
    rows.sort(key=lambda r:(not r['accepted'],r['distance'],r['max_spread']))
    return dict(frames=n,fps=fps,requested=list(requested),track=track_stats,candidates=rows,scope='Spatial eligibility checks only the depth and lighting anchor; temporal warnings and full composition require review. No ground-plane inference.')
