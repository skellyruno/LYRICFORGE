"""Bridge calibrated selected-object isolation to the existing PNG atlas editor.
No automatic localization, inferred walking, or identity of real people.
"""
import os
from pathlib import Path
import tempfile
import cv2 as cv
import numpy as np
from studio_mv_object_matte import isolate_shot
from studio_mv_edge_matte import refine_edge
from studio_mv_sprite_atlas import atlas_frames


def _layout(n,w,h):
    options=[]
    for c in range(1,13):
        if n%c:continue
        r=n//c
        if r>12:continue
        scale=min(1.,2048/(c*w),2048/(r*h))
        tw,th=int(w*scale),int(h*scale)
        if min(tw,th)>=16:options.append((scale,-max(c*tw,r*th),c,r,tw,th))
    if not options:raise ValueError('Choose 6–120 frames with a supported rectangular atlas grid')
    _,_,c,r,tw,th=max(options)
    return c,r,tw,th


def export_isolation_atlas(frames,matte,*,memory,object_name,output,edge_radius=3,proposals=None,temporal=False,cancel=lambda:None):
    """All-or-nothing PNG, compatible with atlas_frames and 24fps editor.
    Frames must be consecutive 24fps pictures in the same explicitly selected region.
    Crop once to the union of all silhouettes; never recenter each frame.
    """
    n=len(frames);output=Path(output)
    if not 6<=n<=120 or output.suffix.lower()!='.png' or output.is_symlink() or not output.parent.is_dir():raise ValueError('Invalid isolation atlas output or shot length')
    if type(edge_radius) is not int or not 0<=edge_radius<=5 or type(temporal) is not bool or (temporal and not edge_radius):raise ValueError('Invalid atlas edge radius or temporal mode')
    if not any(n%c==0 and n//c<=12 for c in range(1,13)):raise ValueError('Choose a shot length with a supported rectangular atlas grid')
    masks,rows=isolate_shot(frames,matte,memory=memory,object_name=object_name,require_complete=True,proposals=proposals,cancel=cancel)
    return _publish_atlas(frames,masks,rows,output,edge_radius=edge_radius,temporal=temporal,cancel=cancel)

def _publish_atlas(frames,masks,rows,output,*,edge_radius,temporal,cancel,rim_radius=0):
    n=len(frames);output=Path(output)
    soft=None;edge_rows=[];rim_rows=[]
    if temporal:
        from studio_mv_temporal_edge import temporal_edges
        soft,edge_rows=temporal_edges(frames,[cv.GaussianBlur(m,(3,3),.65) for m in masks],radius=edge_radius,cancel=cancel)
    h,w=frames[0].shape[:2];left,top,right,bottom=w,h,0,0
    for a in masks:
        y,x=np.where(a>.5);left=min(left,int(x.min()));top=min(top,int(y.min()));right=max(right,int(x.max())+1);bottom=max(bottom,int(y.max())+1)
    pad=edge_radius+2;l,t,r,b=max(0,left-pad),max(0,top-pad),min(w,right+pad),min(h,bottom+pad)
    c,nr,tw,th=_layout(n,r-l,b-t);sheet=np.zeros((nr*th,c*tw,4),np.uint8)
    for i,(frame,mask) in enumerate(zip(frames,masks)):
        cancel();color=frame;alpha=mask
        if edge_radius:
            prior=soft[i] if soft is not None else cv.GaussianBlur(mask,(3,3),.65)
            if rim_radius:
                from studio_mv_rim_cleanup import prune_background_rim
                prior,rr=prune_background_rim(frame,prior,radius=rim_radius);rim_rows.append(rr)
            color,alpha,_=refine_edge(frame,prior,edge_radius)
        # Resample in premultiplied space, then restore straight BGRA for PNG.
        a=alpha[t:b,l:r,None];pm=np.concatenate((color[t:b,l:r].astype(np.float32)/255*a,a),axis=2)
        pm=cv.resize(pm,(tw,th),interpolation=cv.INTER_AREA);a=pm[:,:,3:4]
        tile=np.rint(np.clip(np.concatenate((pm[:,:,:3]/np.maximum(a,1e-6),a),axis=2),0,1)*255).astype(np.uint8)
        tile[tile[:,:,3]==0,:3]=0
        y,x=i//c*th,i%c*tw;sheet[y:y+th,x:x+tw]=tile
    with tempfile.TemporaryDirectory(prefix='.isolated-',dir=output.parent) as tmp:
        p=Path(tmp)/'atlas.png'
        if not cv.imwrite(str(p),sheet):raise RuntimeError('Cannot encode isolation atlas')
        _,reg=atlas_frames(p,c,nr,n,cancel=cancel)
        cancel();os.replace(p,output)
    return {**({'rim_cleanup':True,'mean_rim_alpha_removed':float(np.mean([r['removed_fraction'] for r in rim_rows])),'rim_frames_applied':sum(r['applied'] for r in rim_rows)} if rim_radius else {}),'temporal_edges':bool(temporal),'mean_edge_trust':float(np.mean([r['trusted_fraction'] for r in edge_rows])) if edge_rows else None,'frames':n,'fps':24,'columns':c,'rows':nr,'tile_size':[tw,th],'source_crop':[l,t,r,b],'registration':reg,'min_object_score':min(x['object_score'] for x in rows),'min_mask_agreement':min(x['mask_agreement'] for x in rows[1:]),'min_flow_consistency':min(x['flow_consistency'] for x in rows[1:])}


def export_localized_atlas(frames,locator,matte,*,memory,object_name,output,edge_radius=3,matte_guided=False,temporal=False,cancel=lambda:None):
    """Research-only automatic ROI preflight followed by unchanged strict atlas export.

    No fallback to a guessed crop, no per-frame recentering, no output on rejection.
    The locator and the crop memory require independent calibration.
    """
    from studio_mv_object_locator import locate_shot
    if locator.name!=object_name or object_name not in memory.policy:raise ValueError('Calibrate the selected fictional object first')
    box,rows=locate_shot(frames,locator,cancel=cancel)
    x,y,X,Y=box
    proposals=[tuple(int(v) for v in (r['box'][0]-x,r['box'][1]-y,r['box'][2]-x,r['box'][3]-y)) for r in rows] if matte_guided else None
    result=export_isolation_atlas([f[y:Y,x:X] for f in frames],matte,memory=memory,object_name=object_name,output=output,edge_radius=edge_radius,proposals=proposals,temporal=temporal,cancel=cancel)
    result['matte_guided_recognition']=bool(matte_guided)
    result['automatic_roi']=list(box)
    result['min_localization_score']=min(r['score'] for r in rows)
    from studio_mv_object_locator import iou
    result['min_localization_overlap']=min(iou(a['box'],b['box']) for a,b in zip(rows,rows[1:]))
    return result


def export_dynamic_atlas(frames,locator,matte,*,memory,object_name,output,edge_radius=3,temporal=False,max_gap=3,rim_radius=0,cancel=lambda:None):
    """Fresh per-frame crops with bounded bracket recovery; fixed output coordinates."""
    from studio_mv_dynamic_isolation import dynamic_masks
    n=len(frames);output=Path(output)
    if not 6<=n<=120 or output.suffix.lower()!='.png' or output.is_symlink() or not output.parent.is_dir():raise ValueError('Invalid isolation atlas output or shot length')
    if type(edge_radius) is not int or not 0<=edge_radius<=5 or type(temporal) is not bool or (temporal and not edge_radius):raise ValueError('Invalid atlas edge radius or temporal mode')
    if not any(n%c==0 and n//c<=12 for c in range(1,13)):raise ValueError('Choose a shot length with a supported rectangular atlas grid')
    if type(rim_radius) is not int or (rim_radius!=0 and (not 4<=rim_radius<=12 or not edge_radius)):raise ValueError('Invalid optional rim cleanup radius')
    masks,rows=dynamic_masks(frames,locator,matte,memory=memory,object_name=object_name,max_gap=max_gap,cancel=cancel)
    # Reject an excessive travel envelope instead of shrinking an entire frame into each sprite.
    h,w=frames[0].shape[:2];boxes=[cv.boundingRect((a>=.5).astype(np.uint8)) for a in masks]
    x,y=min(b[0] for b in boxes),min(b[1] for b in boxes);X,Y=max(b[0]+b[2] for b in boxes),max(b[1]+b[3] for b in boxes)
    if (X-x)*(Y-y)>.65*w*h:raise ValueError('Dynamic animation envelope too broad')
    result=_publish_atlas(frames,masks,rows,output,edge_radius=edge_radius,temporal=temporal,cancel=cancel,rim_radius=rim_radius)
    result.update(dynamic_crops=True,detected_frames=sum(r['location_method']=='detected' for r in rows),bracketed_frames=sum(r['location_method']=='bracketed' for r in rows),min_bracket_agreement=min((r['bracket_agreement'] for r in rows if 'bracket_agreement' in r),default=None))
    return result
