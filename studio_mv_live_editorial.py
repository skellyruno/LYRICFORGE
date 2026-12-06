"""Opt-in editorial layers on the saved 30fps sequence; no new media or audio."""
import math
from pathlib import Path
from studio_evolution import MODES


def config(layer):
    mode=layer.get('mode','collage');delay=layer.get('delay_frames',8)
    if mode in MODES:
        from studio_evolution import config as evolution_config
        return evolution_config(layer)
    if mode not in ('ghost','collage') or type(delay) is not int or not 1<=delay<=16:raise ValueError('Invalid editorial mode or delay')
    result={'mode':mode,'delay_frames':delay}
    if mode=='ghost':
        shift=layer.get('shift',.20);opacity=layer.get('opacity',.40);pulse=layer.get('pulse',False);refine=layer.get('refine_matte',True);region=layer.get('region',[.2,.2,.4,.6])
        if type(shift) not in (int,float) or not math.isfinite(shift) or not -.45<=shift<=.45 or type(opacity) not in (int,float) or not math.isfinite(opacity) or not 0<opacity<=.8 or type(pulse) is not bool or type(refine) is not bool:raise ValueError('Invalid ghost controls')
        if not isinstance(region,(list,tuple)) or len(region)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) for v in region):raise ValueError('Invalid performer region')
        x,y,w,h=region
        if min(x,y)<0 or min(w,h)<.05 or x+w>1 or y+h>1:raise ValueError('Invalid performer region')
        result.update(shift=float(shift),opacity=float(opacity),pulse=pulse,refine_matte=refine,region=list(region))
    return result


def validate(state,layer):
    cfg=config(layer);at=layer['at'];length=layer['length']
    limit=900 if cfg['mode'] in MODES else 300
    minimum=24 if cfg['mode'] in MODES else cfg['delay_frames']+3
    if type(at) is not int or type(length) is not int or at<0 or not minimum<=length<=limit:raise ValueError('Editorial shot must be within its supported duration')
    cursor=0;inside=False
    for p in state['base']['pieces']:
        end=cursor+p['length'];inside|=cursor<=at and at+length<=end;cursor=end
    if not inside:raise ValueError('Editorial shot must stay within one base piece')
    for other in state['layers']:
        if other['id']!=layer['id'] and other['kind'] in ('visual','tracked','participant','editorial') and at<other['at']+other['length'] and other['at']<at+length:raise ValueError('Editorial shot cannot overlap another picture layer')
    for t in state['transitions']:
        if at<t['at']+t['half'] and t['at']-t['half']<at+length:raise ValueError('Editorial shot cannot overlap a transition')


def render(base,layer,output,width,height,*,cancel=lambda:None,performer_factory=None):
    if layer.get('mode') in MODES:
        from studio_evolution import render as evolution_render
        return evolution_render(base,layer,output,width,height,cancel=cancel)
    from studio_mv_scene_render import render_recipe
    cfg=config(layer);length=layer['length'];at=layer['at']
    shot={'mode':cfg['mode'],'delay_frames':cfg['delay_frames']}
    if cfg['mode']=='ghost':shot.update(offset=cfg['shift'],opacity=cfg['opacity'],pulse=cfg['pulse'],refine_matte=cfg['refine_matte'],region=cfg['region'],require_complete=False)
    recipe=dict(fps=30,frames=length,size=[width,height],sources={'base':str(Path(base))},performance=[0,length,'base',at],layers={'base':shot})
    report=render_recipe(recipe,output,cancel=cancel,performer_factory=performer_factory)
    if report['frames']!=length:raise RuntimeError('Editorial shot clock mismatch')
    return report['shots'][0]
