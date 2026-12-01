"""Explicit, opt-in scene-recipe export. Not wired into the editor or presets.
Local CFR sources only, bounded preview render, atomic publication after validation.
"""
import json
from collections import deque
from studio_mv_editorial import GhostHistory, collage, refine_subject
from studio_mv_subject_gate import corroborate
import math
import os
from pathlib import Path
import subprocess
import tempfile
import cv2 as cv
import numpy as np
from studio_mv_scene import story_plan, place_layer, title_asset, DepthPlacement, SelectedMatte
from studio_mv_surreal import radial, selected_subject, warp_environment
from studio_mv_participant import Participant, motion_at
from studio_mv_depth_audit import audit_participant_depth
from studio_mv_participant_track import tracked_motion


def tracked_projection(path,start,n,fps,w,h,cfg,cancel):
    """Preflight an explicitly selected surface using the existing strict tracker."""
    from studio_planar_track import track
    region=cfg['track_region'];quad=np.asarray(cfg['quad'],dtype=np.float64)
    if quad.shape!=(4,2) or not np.isfinite(quad).all():raise ValueError('Invalid tracked quad')
    if len(region)!=4 or not all(math.isfinite(v) for v in region):raise ValueError('Invalid track region')
    x,y,rw,rh=region
    anchor=cfg.get('depth_anchor')
    if anchor is not None and (len(anchor)!=2 or not x<=anchor[0]<=x+rw or not y<=anchor[1]<=y+rh):raise ValueError('Depth anchor must be inside tracked region')
    if n/fps<.2:raise ValueError('Tracked projection needs at least 0.2 seconds')
    result=track(path,start/fps,n/fps,region,mode='perspective',recover=False,cancel=cancel)
    rows=result['frames']
    if len(rows)!=n or result['source_first_frame']!=start or abs(result['fps']-fps)>.001:raise ValueError('Tracked projection clock mismatch')
    points=quad/np.array([w,h]);points=np.vstack((points,anchor)) if anchor is not None else points
    projected=[]
    for i,row in enumerate(rows):
        cancel();m=np.asarray(row['matrix'],np.float64)
        if row['frame']!=i or not row.get('visible') or m.shape!=(3,3) or not np.isfinite(m).all():raise ValueError('Invalid tracked surface frame')
        hom=np.column_stack((points,np.ones(len(points))))@m.T
        den=hom[:,2]
        if np.any(np.abs(den)<.2) or np.min(den)*np.max(den)<=0:raise ValueError('Unstable projection plane')
        xy=hom[:,:2]/den[:,None];q=xy[:4]*np.array([w,h]);a=xy[4].tolist() if anchor is not None else None
        if not np.isfinite(xy).all() or not cv.isContourConvex(q.astype(np.float32)) or cv.contourArea(q.astype(np.float32))<4 or np.any(np.abs(xy)>2) or (a is not None and not all(0<=v<=1 for v in a)):raise ValueError('Tracked projection left valid plane')
        projected.append((q,a))
    return projected,{'min_track_confidence':min(r['confidence'] for r in rows),'max_track_error_px':max(r['error_px'] for r in rows)}


def render_recipe(recipe, output, *, depth_factory=None, performer_factory=None, cancel=lambda:None):
    fps=recipe['fps'];total=recipe['frames'];w,h=recipe['size']
    if type(fps) is not int or fps not in (24,25,30) or type(total) is not int or not 1<=total<=30*fps:raise ValueError('Scene preview must contain 1 frame to 30 seconds at 24/25/30fps')
    if any(type(x) is not int or x%2 or not 16<=x<=1920 for x in (w,h)):raise ValueError('Invalid even preview dimensions')
    sources=recipe['sources'];layers=recipe.get('layers',{})
    if not isinstance(sources,dict) or not 1<=len(sources)<=12 or not isinstance(layers,dict) or set(layers)-set(sources):raise ValueError('Invalid scene sources')
    plan=story_plan(total,recipe.get('opening'),recipe.get('ending'),recipe['performance'],recipe.get('inserts',[]))
    if len(plan)>32 or any(row[2] not in sources for row in plan):raise ValueError('Unknown or excessive story intervals')
    output=Path(output).resolve();paths={k:Path(v).resolve(strict=True) for k,v in sources.items()}
    if output.suffix.lower()!='.mp4' or output in paths.values():raise ValueError('Use a separate MP4 output')
    if any(not isinstance(v,dict) for v in layers.values()):raise ValueError('Invalid scene layer configuration')
    asset_paths={k:Path(v['asset']).resolve(strict=True) for k,v in layers.items() if 'asset' in v}
    plate_paths={k:Path(v['plate']).resolve(strict=True) for k,v in layers.items() if 'plate' in v}
    sprite_paths={}
    for name,cfg in layers.items():
        if cfg.get('mode')!='participant':continue
        sprites=cfg.get('sprites')
        if sprites is not None:
            if 'asset' in cfg or not isinstance(sprites,list) or not 1<=len(sprites)<=150 or not all(isinstance(s,str) for s in sprites):raise ValueError('Invalid participant sprite sequence')
            sprite_paths[name]=[Path(s).resolve(strict=True) for s in sprites]
            if any(s.suffix.lower()!='.png' or not s.is_file() or s.stat().st_size>32*1024*1024 for s in sprite_paths[name]):raise ValueError('Invalid participant sprite file')
        elif 'asset' not in cfg:raise ValueError('Participant needs artwork')
        elif asset_paths[name].suffix.lower()!='.png' or asset_paths[name].stat().st_size>32*1024*1024:raise ValueError('Invalid participant artwork file')
    if output in asset_paths.values() or output in plate_paths.values() or any(output in paths for paths in sprite_paths.values()):raise ValueError('Output would overwrite an asset')
    assets={k:cv.imread(str(v),cv.IMREAD_UNCHANGED) for k,v in asset_paths.items()};plates={k:cv.imread(str(v),cv.IMREAD_COLOR) for k,v in plate_paths.items()}
    for name,cfg in layers.items():
        if not isinstance(cfg,dict) or cfg.get('mode') not in ('projection','radial','warp','participant','ghost','collage'):raise ValueError('Unknown scene layer')
        if 'ground_contact' in cfg and (type(cfg['ground_contact']) is not bool or cfg['mode']!='participant' or (cfg['ground_contact'] and (type(cfg.get('shadow',.25)) not in (int,float) or not 0<cfg.get('shadow',.25)<=.6))):raise ValueError('Ground contact requires participant contact shade')
        if 'ambient_relight' in cfg and (type(cfg['ambient_relight']) is not bool or cfg['mode']!='participant' or (cfg['ambient_relight'] and cfg.get('exposure_match') is not True)):raise ValueError('Ambient relight requires participant exposure matching')
        if 'depth_edge_refine' in cfg:
            if type(cfg['depth_edge_refine']) is not bool or cfg['mode'] not in ('projection','participant') or 'depth_anchor' not in cfg or 'static_surface' in cfg:raise ValueError('Edge refinement requires a moving relative-depth scene')
        if 'depth_scale_lock' in cfg:
            if type(cfg['depth_scale_lock']) is not bool or cfg['mode'] not in ('projection','participant') or 'depth_anchor' not in cfg or 'static_surface' in cfg:raise ValueError('Scale lock requires a moving relative-depth scene')
        if cfg['mode']=='projection':
            art=assets.get(name)
            if art is None or art.ndim!=3 or art.shape[2]!=4 or art.dtype!=np.uint8 or max(art.shape[:2])>4096 or not np.any(art[:,:,3]):raise ValueError('Projection needs a valid transparent image')
            if cfg.get('title','off') not in ('off','reveal','hide'):raise ValueError('Unknown title animation')
        if cfg['mode']=='participant':
            anchor=cfg.get('depth_anchor');motion=cfg.get('motion')
            if not isinstance(anchor,(list,tuple)) or len(anchor)!=2 or not all(isinstance(v,(int,float)) and math.isfinite(v) and 0<=v<=1 for v in anchor):raise ValueError('Invalid participant depth anchor')
            if not isinstance(motion,(list,tuple)) or not motion or any(not isinstance(row,(list,tuple)) or len(row)!=4 or not all(isinstance(v,(int,float)) for v in row) for row in motion):raise ValueError('Invalid participant motion')
            motion_at(motion,0)
            if type(cfg.get('contact_lock',False)) is not bool or (cfg.get('contact_lock',False) and name not in sprite_paths):raise ValueError('Contact lock requires an animated sprite sequence')
            if name in sprite_paths and cfg.get('registration') is None:raise ValueError('Animated sprites require stable registration')
            if name not in sprite_paths:
                art=assets.get(name)
                if art is None or art.ndim!=3 or art.shape[2]!=4 or art.dtype!=np.uint8 or max(art.shape[:2])>4096 or not np.any(art[:,:,3]):raise ValueError('Participant needs a valid transparent image')
        if cfg['mode']=='radial' and (name not in plates or plates[name] is None or plates[name].shape[:2]!=(h,w)):raise ValueError('Radial plate must match output dimensions')
        if cfg['mode'] in ('ghost','collage'):
            delay=cfg.get('delay_frames',8)
            if type(delay) is not int or not 1<=delay<=16:raise ValueError('Invalid editorial delay')
            if cfg['mode']=='ghost':
                region=cfg.get('region')
                if not isinstance(region,(tuple,list)) or len(region)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) for v in region):raise ValueError('Select a valid performer region')
                x,y,rw,rh=region
                if min(x,y)<0 or min(rw,rh)<=0 or x+rw>1 or y+rh>1:raise ValueError('Select a valid performer region')
                GhostHistory(delay,cfg.get('offset',.20),cfg.get('opacity',.40),cfg.get('pulse',False))
        if cfg['mode'] in ('radial','ghost') and type(cfg.get('refine_matte',cfg['mode']=='ghost')) is not bool:raise ValueError('Invalid matte refinement setting')
        if cfg['mode'] in ('radial','ghost') and type(cfg.get('require_complete',cfg['mode']=='radial')) is not bool:raise ValueError('Invalid complete subject setting')
    audio=recipe.get('audio');audio=Path(audio).resolve(strict=True) if audio else None
    if audio==output:raise ValueError('Output would overwrite audio')
    duration=total/fps
    if audio:
        probe=subprocess.run(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=codec_name,duration','-of','json',str(audio)],capture_output=True,check=True,timeout=30)
        try:
            stream=json.loads(probe.stdout)['streams'][0];audio_seconds=float(stream['duration'])
            if stream['codec_name'] not in ('aac','alac','mp3'):raise ValueError('Incompatible audio codec')
        except (ValueError,KeyError,IndexError,TypeError):raise ValueError('Cannot verify audio duration') from None
        if not math.isfinite(audio_seconds) or audio_seconds+1e-6<duration:raise ValueError('Audio does not cover the scene clock')
    written=0;report=[];depth_model=None;performer=None
    def check_video(path):
        info=json.loads(subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=avg_frame_rate,r_frame_rate,width,height','-of','json',str(path)],capture_output=True,check=True,timeout=30).stdout)
        from fractions import Fraction
        try:s=info['streams'][0];rates=[Fraction(s[k]) for k in ('avg_frame_rate','r_frame_rate')]
        except (KeyError,IndexError,ZeroDivisionError,ValueError):raise ValueError('Unusable source clock') from None
        if any(abs(float(rate)-fps)>.001 for rate in rates) or (s['width'],s['height'])!=(w,h):raise ValueError('Normalize source dimensions and CFR clock before scene rendering')
    for path in paths.values():check_video(path)
    with tempfile.TemporaryDirectory(prefix='.motion-scene-',dir=output.parent) as td:
        temp=Path(td)/'picture.mp4';log=Path(td)/'encoder.log'
        with log.open('wb') as err:
            proc=subprocess.Popen(['ffmpeg','-v','error','-nostdin','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r',str(fps),'-i','pipe:0','-an','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-movflags','+faststart',str(temp)],stdin=subprocess.PIPE,stderr=err,stdout=subprocess.DEVNULL)
            try:
                for at,n,name,start in plan:
                    cancel();cfg=layers.get(name,{});mode=cfg.get('mode');cap=cv.VideoCapture(str(paths[name]));stats={'source':name,'frames':n,'mode':mode or 'original','visibility':[]}
                    try:
                        if not cap.isOpened() or not cap.set(cv.CAP_PROP_POS_FRAMES,start):raise ValueError('Cannot seek scene source')
                        if int(round(cap.get(cv.CAP_PROP_POS_FRAMES)))!=start:raise ValueError('Scene source seek mismatch')
                        depth=None;placement=None;matte=None;projection=None
                        if mode=='projection' and 'track_region' in cfg:
                            projection,metrics=tracked_projection(paths[name],start,n,fps,w,h,cfg,cancel);stats.update(metrics)
                        if mode=='projection' and 'depth_anchor' in cfg:
                            from studio_scene_depth import RelativeDepth,TemporalDepth
                            if depth_model is None:depth_model=depth_factory() if depth_factory else RelativeDepth()
                            depth=TemporalDepth(depth_model,lock_scale=cfg.get('depth_scale_lock',False),refine_edges=cfg.get('depth_edge_refine',False));placement=DepthPlacement()
                        if mode=='participant':
                            from studio_scene_depth import RelativeDepth,TemporalDepth
                            if depth_model is None:depth_model=depth_factory() if depth_factory else RelativeDepth()
                            depth=TemporalDepth(depth_model,lock_scale=cfg.get('depth_scale_lock',False),refine_edges=cfg.get('depth_edge_refine',False));participant=Participant();static=None
                            if 'static_surface' in cfg:
                                if 'track_region' in cfg:raise ValueError('Stationary surface cannot use camera tracking')
                                from studio_mv_static_surface import StaticSurfaceDepth
                                def frames():
                                    for i in range(n):
                                        cancel();ok,f=cap.read()
                                        if not ok or f.shape!=(h,w,3) or int(round(cap.get(cv.CAP_PROP_POS_FRAMES)))!=start+i+1:raise ValueError('Incomplete stationary source')
                                        yield f
                                static=StaticSurfaceDepth(depth_model,frames(),cfg['static_surface'],cancel=cancel);depth=static
                                if not cap.set(cv.CAP_PROP_POS_FRAMES,start) or int(round(cap.get(cv.CAP_PROP_POS_FRAMES)))!=start:raise ValueError('Cannot rewind stationary source')
                            if name in sprite_paths and len(sprite_paths[name])!=n:raise ValueError('Sprite count must match participant shot')
                            if cfg['motion'][0][0]!=0 or cfg['motion'][-1][0]!=n-1:raise ValueError('Participant motion must bracket shot')
                            stats['contact_support']=[];stats['contact_offset']=[];stats['contact_footprints']=[];stats['depth_levels']=[];participant_motion=None
                            if 'track_region' in cfg:
                                participant_motion,track_stats=tracked_motion(paths[name],start,n,fps,cfg['track_region'],cfg['motion'],cfg['depth_anchor'],cancel=cancel);stats.update(track_stats)
                        if mode in ('radial','ghost'):
                            from studio_performer import Performer,choose
                            if performer is None:performer=performer_factory() if performer_factory else Performer(body=True,mask=any(v.get('mode')=='ghost' for v in layers.values()))
                            matte=SelectedMatte(require_complete=cfg.get('require_complete',mode=='radial'));region=cfg['region']
                        if mode in ('ghost','collage'):
                            delay=cfg.get('delay_frames',8)
                            if n<=delay:raise ValueError('Editorial shot must exceed the donor delay')
                            stats['effect_frames']=0
                            if mode=='ghost':ghost=GhostHistory(delay,cfg.get('offset',.20),cfg.get('opacity',.40),cfg.get('pulse',False))
                            else:history=deque(maxlen=delay+1);previous=None
                        for j in range(n):
                            cancel();ok,frame=cap.read()
                            if not ok or frame.shape!=(h,w,3) or int(round(cap.get(cv.CAP_PROP_POS_FRAMES)))!=start+j+1:raise ValueError('Incomplete scene footage')
                            t=j/max(1,n-1);result=frame
                            if mode=='projection':
                                art=assets[name];occ=None
                                quad,anchor=projection[j] if projection is not None else (cfg['quad'],cfg.get('depth_anchor'))
                                if depth is not None:
                                    d,info=depth.update(frame)
                                    if info['cut']:raise ValueError('Depth shot contains a picture cut')
                                    _,visible,occ=placement.update(frame,d,anchor,art,quad,render=False);stats['visibility'].append(visible['visible_ink'])
                                title=cfg.get('title','off')
                                if title!='off':art=title_asset(art,t if title=='reveal' else 1-t)
                                result=place_layer(frame,art,quad,foreground=occ,shadow=cfg.get('shadow',0.),reflection=cfg.get('reflection',0.),light=cfg.get('light',0.),opacity=cfg.get('opacity',1.))
                            elif mode=='participant':
                                d,info=depth.update(frame)
                                if info['cut']:raise ValueError('Depth shot contains a picture cut')
                                art=cv.imread(str(sprite_paths[name][j]),cv.IMREAD_UNCHANGED) if name in sprite_paths else assets[name]
                                if art is None:raise ValueError('Unreadable participant sprite')
                                pos,anchor=participant_motion[j] if participant_motion is not None else (motion_at(cfg['motion'],j),cfg['depth_anchor'])
                                if static is not None:static.check_placement(art,pos,anchor,cfg.get('registration'),cfg.get('contact_lock',False))
                                result,metrics=participant.render(frame,d,art,pos,anchor,shadow=cfg.get('shadow',.25),light=cfg.get('light',.6),opacity=cfg.get('opacity',1.),registration=cfg.get('registration'),contact_lock=cfg.get('contact_lock',False),exposure_match=cfg.get('exposure_match',False),ambient_relight=cfg.get('ambient_relight',False),ground_contact=cfg.get('ground_contact',False))
                                if static is not None:static.verify_output(frame,result)
                                stats['visibility'].append(metrics['visible']);stats['contact_support'].append(metrics['contact_support']);stats['contact_offset'].append(metrics['contact_offset_px']);stats['contact_footprints'].append(metrics['contact_footprints']);stats['depth_levels'].append(metrics['depth'])
                                if 'ground_contact' in metrics:stats.setdefault('ground_receivers',[]).append(metrics['ground_contact'])
                                if 'ambient_field' in metrics:stats.setdefault('ambient_fields',[]).append(metrics['ambient_field'])
                            elif mode in ('radial','ghost'):
                                row=choose(performer.detect(frame,'pose'),region)
                                alpha=selected_subject(frame,row,strict=True) if mode=='ghost' else selected_subject(frame,row)
                                if mode=='ghost':
                                    if alpha is None:raise ValueError('No unambiguous selected performer')
                                    support=corroborate(alpha,performer.probability(frame))
                                    stats['min_person_support']=min(stats.get('min_person_support',1.),support)
                                alpha,_=matte.update(frame,alpha);region=row['region']
                                donor,alpha=refine_subject(frame,alpha) if cfg.get('refine_matte',mode=='ghost') else (frame,alpha)
                                if mode=='radial':
                                    bg=warp_environment(plates[name],cfg.get('warp',0.),t*2*math.pi)
                                    result=radial(bg,donor,alpha,copies=cfg.get('copies',6),radius=cfg.get('radius',.2),height=cfg.get('height',.3),phase=t*cfg.get('rotation',.4),light=cfg.get('light',0.))
                                else:
                                    result=ghost.render(frame,alpha,subject=donor)
                                    stats['effect_frames']+=int(np.any(result!=frame))
                            elif mode=='collage':
                                small=cv.resize(frame,(96,54),interpolation=cv.INTER_AREA).astype(np.float32)
                                if previous is not None and np.mean(np.abs(small-previous))/255>.18:history.clear()
                                previous=small;history.append(frame.copy())
                                if len(history)>delay:
                                    result=collage(frame,history[0],t);stats['effect_frames']+=int(np.any(result!=frame))
                            elif mode=='warp':result=warp_environment(frame,cfg.get('amount',.10),t*2*math.pi)
                            proc.stdin.write(np.ascontiguousarray(result).tobytes());written+=1
                    finally:cap.release()
                    if mode=='participant' and static is not None:stats['stationary_surface']=static.report()
                    if mode in ('ghost','collage') and stats['effect_frames']==0:raise ValueError('Editorial shot has no visible effect frames')
                    values=stats.pop('visibility')
                    if values:stats.update(min_visible=min(values),max_visible=max(values))
                    if 'ground_receivers' in stats:
                        fields=stats.pop('ground_receivers');stats['ground_contact']={'min_foot_support':min(v['min_foot_support'] for v in fields),'min_receiver_fraction':min(v['receiver_fraction'] for v in fields),'max_receiver_fraction':max(v['receiver_fraction'] for v in fields),'frames':len(fields)}
                    if 'ambient_fields' in stats:
                        fields=stats.pop('ambient_fields');stats['ambient_relight']={'min_supported_fraction':min(v['supported_fraction'] for v in fields),'mean_supported_fraction':sum(v['supported_fraction'] for v in fields)/len(fields),'min_spatial_gain':min(v['gain_min'] for v in fields),'max_spatial_gain':max(v['gain_max'] for v in fields)}
                    if 'contact_support' in stats:
                        contacts=stats.pop('contact_support');stats['depth_audit']=audit_participant_depth(stats.pop('depth_levels'),values,contacts);offsets=stats.pop('contact_offset');footprints=stats.pop('contact_footprints');stats.update(min_contact_support=min(contacts),max_contact_support=max(contacts),max_contact_offset_px=max(offsets),min_contact_footprints=min(footprints),max_contact_footprints=max(footprints))
                    report.append(stats)
                proc.stdin.close()
                if proc.wait(timeout=120) or written!=total:raise RuntimeError('Scene encoder did not finish')
            finally:
                if proc.poll() is None:proc.kill();proc.wait()
                if proc.stdin and not proc.stdin.closed:proc.stdin.close()
        if audio:
            muxed=Path(td)/'muxed.mp4'
            subprocess.run(['ffmpeg','-v','error','-nostdin','-y','-i',str(temp),'-i',str(audio),'-map','0:v:0','-map','1:a:0','-c','copy','-t',f'{duration:.6f}','-movflags','+faststart',str(muxed)],capture_output=True,check=True,timeout=120)
            temp=muxed
        probe=json.loads(subprocess.run(['ffprobe','-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=nb_read_frames,width,height','-of','json',str(temp)],capture_output=True,check=True,timeout=120).stdout)['streams'][0]
        if int(probe['nb_read_frames'])!=total or (probe['width'],probe['height'])!=(w,h):raise RuntimeError('Export frame validation failed')
        subprocess.run(['ffmpeg','-v','error','-xerror','-nostdin','-i',str(temp),'-f','null','-'],capture_output=True,check=True,timeout=120)
        cancel();os.replace(temp,output)
    return {'frames':written,'fps':fps,'seconds':duration,'audio_copy':bool(audio),'shots':report}


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('recipe',type=Path);parser.add_argument('output',type=Path);args=parser.parse_args()
    print(json.dumps(render_recipe(json.loads(args.recipe.read_text(encoding='utf-8')),args.output),indent=2))
