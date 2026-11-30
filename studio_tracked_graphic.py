"""Optional, bounded screen-space graphic compositing on the normalized sequence clock."""
import math
from pathlib import Path

STYLES = {'outline', 'target', 'title', 'decal', 'scene', 'behind', 'subject', 'lettering'}
ASPECTS = {'landscape': (16,9), 'portrait': (9,16), 'square': (1,1)}


def config(layer):
    region = layer.get('region')
    if not isinstance(region, (list, tuple)) or len(region) != 4 or any(type(v) not in (int,float) or not math.isfinite(v) for v in region):
        raise ValueError('Choose a finite normalized tracking rectangle')
    x,y,w,h = region
    if min(x,y)<0 or min(w,h)<.10 or x+w>1.00000001 or y+h>1.00000001:
        raise ValueError('Tracking rectangle must fit inside the frame (minimum 10%)')
    style=layer.get('style','outline'); aspect=layer.get('aspect','landscape'); mode=layer.get('mode','similarity')
    if style not in STYLES or aspect not in ASPECTS or mode not in ('similarity','perspective','pose','hand'):
        raise ValueError('Unsupported tracked graphic setting')
    if style=='lettering' and mode not in ('similarity','perspective'):raise ValueError('Environmental lettering needs a surface anchor')
    if style=='subject' and mode!='pose':raise ValueError('Behind selected performer requires a body anchor')
    text=layer.get('text','')
    if not isinstance(text,str) or len(text)>48 or any(not 32<=ord(c)<=126 for c in text):
        raise ValueError('Use up to 48 printable ASCII characters for the graphic label')
    return dict(region=list(region),style=style,aspect=aspect,mode=mode,text=text)


def validate(state, layer):
    config(layer)
    at,n=layer['at'],layer['length']
    if not 6<=n<=900: raise ValueError('Tracked graphics must last 0.2–30 seconds')
    cursor=0
    for piece in state['base']['pieces']:
        end=cursor+piece['length']
        if cursor<=at and at+n<=end:
            break
        cursor=end
    else: raise ValueError('Tracked graphics cannot cross a picture cut')
    if any(v['kind']=='visual' and v['at']<at+n and at<v['at']+v['length'] for v in state['layers']):
        raise ValueError('Move the tracked graphic away from overlapping picture cutaways')


def write_frames(base, folder, layer, width, height, *, cancel=lambda:None):
    """Generate transparent PNG frames; tracking loss aborts before export publication."""
    try:
        import cv2
        import numpy as np
        from studio_planar_track import track
    except ImportError as exc:
        raise RuntimeError('Tracked graphics require optional OpenCV in the development runtime; ordinary exports are unchanged') from exc
    c=config(layer); a,b=ASPECTS[c['aspect']]
    if width*b!=height*a: raise ValueError('Match the export aspect to the tracked rectangle')
    if max(width,height)>1920: raise ValueError('Tracked graphics support up to 1080p output')
    n=layer['length']
    if c['mode'] in ('pose','hand'):
        from studio_performer import track as performer_track
        result=performer_track(base,layer['at']/30,n/30,c['region'],mode=c['mode'],cancel=cancel,include_matte=c['style']=='subject')
    else:result=track(base,layer['at']/30,n/30,c['region'],mode=c['mode'],recover=c['style'] in ('scene','behind'),cancel=cancel)
    if abs(result['fps']-30)>1e-5 or len(result['frames'])!=n or result['source_first_frame']!=layer['at']:
        raise RuntimeError('Tracking clock does not match sequence frames')
    x,y,w,h=c['region']; x0,y0,x1,y1=round(x*width),round(y*height),min(width-1,round((x+w)*width)),min(height-1,round((y+h)*height))
    canvas=np.zeros((height,width,4),np.uint8); color=(235,230,90,255); line=max(2,round(min(width,height)/300)); font=max(.45,min(width,height)/1050)
    if c['style']=='target':
        cx,cy=(x0+x1)//2,(y0+y1)//2; radius=max(5,min(x1-x0,y1-y0)//3)
        cv2.circle(canvas,(cx,cy),radius,color,line,cv2.LINE_AA)
        cv2.line(canvas,(cx-radius//3,cy),(cx+radius//3,cy),color,line,cv2.LINE_AA)
        cv2.line(canvas,(cx,cy-radius//3),(cx,cy+radius//3),color,line,cv2.LINE_AA)
    elif c['style']=='outline':
        cv2.rectangle(canvas,(x0,y0),(x1,y1),color,line,cv2.LINE_AA)
    if c['style']=='lettering':
        # Actual transparent surface text: no opaque rectangular label behind it.
        label=c['text'] or 'SKELL';face=cv2.FONT_HERSHEY_DUPLEX
        (unit_w,unit_h),unit_bl=cv2.getTextSize(label,face,1.,1)
        font=min(3.0,(x1-x0-12)/max(1,unit_w),(y1-y0-12)/max(1,unit_h+unit_bl))*.86
        if font<.25:raise ValueError('Lettering does not fit the selected surface')
        weight=max(1,round(font*1.4));(tw,th),bl=cv2.getTextSize(label,face,font,weight)
        if tw+8>x1-x0 or th+bl+8>y1-y0:raise ValueError('Lettering does not fit the selected surface')
        cx=(x0+x1-tw)//2;cy=(y0+y1+th-bl)//2
        cv2.putText(canvas,label,(cx,cy),face,font,(240,240,240,245),weight,cv2.LINE_AA)
    elif c['style'] in ('decal','scene','behind','subject'):
        label=c['text'] or 'SKELL';available=max(1,x1-x0-12)
        font=min(font,max(.18,available/max(1,cv2.getTextSize(label,cv2.FONT_HERSHEY_SIMPLEX,1,1)[0][0])))
        (tw,th),bl=cv2.getTextSize(label,cv2.FONT_HERSHEY_SIMPLEX,font,1)
        if tw+8>x1-x0 or th+bl+8>y1-y0:raise ValueError('Decal label does not fit the selected surface')
        cx=(x0+x1-tw)//2;cy=(y0+y1+th)//2
        cv2.rectangle(canvas,(x0,y0),(x1,y1),(25,25,25,110 if c['style']=='decal' else 38),-1)
        cv2.putText(canvas,label,(cx,cy),cv2.FONT_HERSHEY_SIMPLEX,font,(245,245,245,220),1,cv2.LINE_AA)
    elif c['text'] or c['style']=='title':
        label=c['text'] or 'TRACKED'; (tw,th),bl=cv2.getTextSize(label,cv2.FONT_HERSHEY_SIMPLEX,font,line)
        if tw+16>width: raise ValueError('Graphic label too wide for this export')
        tx=min(x0,width-tw-16); ty=max(th+12,min(y0-7,height-bl-8))
        cv2.rectangle(canvas,(tx,ty-th-8),(tx+tw+14,ty+bl+5),(18,18,18,230),-1)
        cv2.putText(canvas,label,(tx+7,ty),cv2.FONT_HERSHEY_SIMPLEX,font,color,line,cv2.LINE_AA)
    folder=Path(folder); folder.mkdir()
    import shutil
    # Keep temporary alpha frames bounded; fail cleanly if storage is exhausted.
    if shutil.disk_usage(folder).free<64*1024*1024:raise RuntimeError('Insufficient space for tracked graphics')
    scale=np.diag([width,height,1.]); inverse=np.diag([1/width,1/height,1.])
    cap=None;reference=None;occluded=0;semantic_hidden=0;matte=None
    try:
        if c['style']=='behind':
            from studio_performer import Performer,TemporalMatte
            matte=TemporalMatte(Performer(mask=True))
        if c['style'] in ('scene','behind','lettering'):
            from studio_scene_composite import composite
            cap=cv2.VideoCapture(str(base));cap.set(cv2.CAP_PROP_POS_FRAMES,layer['at'])
        for i,row in enumerate(result['frames']):
            cancel(); m=np.array(row['matrix'],dtype=float)
            if m.shape==(2,3):m=np.vstack([m,[0,0,1]])
            if m.shape!=(3,3) or not np.isfinite(m).all():raise RuntimeError('Invalid track transform')
            px=scale@m@inverse
            if cap is not None:
                ok,current=cap.read()
                if not ok or current.shape[:2]!=(height,width):raise RuntimeError('Scene compositing clock or dimensions changed')
                if reference is None:reference=current.copy()
                if not row.get('visible',True):warped=np.zeros_like(canvas)
                else:
                    art=canvas
                    if c['style']=='lettering':
                        # Reveal and conceal on the selected plane, not screen-space.
                        from studio_mv_scene import title_asset
                        ramp=max(1,min(18,n//3));progress=min(1.,i/ramp,(n-1-i)/ramp)
                        art=canvas.copy();art[y0:y1+1,x0:x1+1]=title_asset(canvas[y0:y1+1,x0:x1+1],progress)
                    warped,pixels=composite(reference,current,art,px);occluded+=pixels
                    if matte is not None:
                        foreground,coverage=matte.update(current)
                        if coverage<.003:
                            warped[:]=0;semantic_hidden+=1
                        else:warped[:,:,3]=np.rint(warped[:,:,3]*(1-foreground)).astype(np.uint8)
            else:
                warped=cv2.warpPerspective(canvas,px,(width,height),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=(0,0,0,0))
                if c['style']=='subject':
                    from studio_performer_continuity import subject_matte
                    foreground=subject_matte(row.get('subject_matte'),width,height)
                    if not row.get('visible',True) or foreground is None:warped[:]=0;semantic_hidden+=1
                    else:warped[:,:,3]=np.rint(warped[:,:,3]*(1-foreground)).astype(np.uint8)
            if i%30==0 and shutil.disk_usage(folder).free<64*1024*1024:raise RuntimeError('Insufficient space for tracked graphics')
            if not cv2.imwrite(str(folder/f'{i:04d}.png'),warped,[cv2.IMWRITE_PNG_COMPRESSION,1]):raise RuntimeError('Could not write tracked graphic frame')
    finally:
        if cap is not None:cap.release()
    visible=[r for r in result['frames'] if r.get('visible',True)]
    return {'frames':n,'min_confidence':min(r['confidence'] for r in visible),'max_error_px':max(r['error_px'] for r in visible),'mode':c['mode'],'hidden_frames':result['hidden_frames'],'reacquisitions':result['reacquisitions'],'occluded_graphic_pixels':occluded,'semantic_hidden_frames':semantic_hidden}



def preview_source(state, at):
    """Resolve the current sequence picture to an internal asset ID and source frame."""
    if type(at) is not int or not 0<=at<state['base']['frames']:raise ValueError('Choose a frame inside the sequence')
    cursor=0
    for p in state['base']['pieces']:
        if cursor<=at<cursor+p['length']:
            return p['asset'],p['start']+at-cursor
        cursor+=p['length']
    raise ValueError('Frame is outside the sequence')


def preview_frame(state, assets, at, width, height):
    """Return a bounded JPEG reference frame. VFR source seeks are approximate."""
    import subprocess, os
    asset, frame=preview_source(state,at); path=Path(assets[asset]['path'])
    if not path.is_file() or path.is_symlink():raise ValueError('Missing picture asset')
    # Fit exactly the same canvas aspect as the sequence export. No OpenCV required.
    factor=min(1,960/max(width,height)); w=max(2,round(width*factor/2)*2); h=max(2,round(height*factor/2)*2)
    vf=f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1'
    result=subprocess.run(['ffmpeg','-hide_banner','-nostdin','-v','error','-ss',f'{frame/30:.9f}','-i',str(path.resolve()),'-map','0:v:0','-frames:v','1','-vf',vf,'-c:v','mjpeg','-q:v','3','-f','image2pipe','pipe:1'],capture_output=True,timeout=15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode or not result.stdout.startswith(b'\xff\xd8') or len(result.stdout)>1_500_000:raise ValueError('Could not decode tracking reference frame')
    return result.stdout


# Optional discovery requests must not monopolize the editor worker pool.
from threading import BoundedSemaphore
_DISCOVERY_SLOTS=BoundedSemaphore(2)

def discover(state, assets, at, width, height, kind, image, length=30):
    """Verify automatic proposals over a real, bounded, normalized shot sample.

    The first 1–1.5 seconds are analyzed continuously. This is a screening
    check, not a guarantee of the complete requested track.
    """
    from studio_tracking_discovery import propose
    from studio_planar_track import track
    import os, subprocess, tempfile, time
    try:
        import cv2
    except ImportError as exc:raise RuntimeError('Automatic region discovery requires optional OpenCV') from exc
    if type(length) is not int or not 6<=length<=900:raise ValueError('Choose a 0.2–30 second tracking duration')
    if not _DISCOVERY_SLOTS.acquire(blocking=False):raise RuntimeError('Tracking discovery is busy; try again')
    try:
        asset,src=preview_source(state,at);path=Path(assets[asset]['path'])
        if not path.is_file() or path.is_symlink():raise ValueError('Missing picture asset')
        cursor=0;remaining=0
        for p in state['base']['pieces']:
            end=cursor+p['length']
            if cursor<=at<end:
                remaining=end-at;break
            cursor=end
        frames=min(length,45,remaining)
        if frames<6:return image,[],0,'Less than 0.2 uninterrupted seconds remain in this shot'
        # Match the fitted 30fps export canvas, limiting the analysis resolution.
        factor=min(1,960/max(width,height));w=max(2,round(width*factor/2)*2);h=max(2,round(height*factor/2)*2)
        vf=f'fps=30,scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p'
        with tempfile.TemporaryDirectory(prefix='motion-discovery-') as tmp:
            clip=Path(tmp)/'sample.mp4'
            proc=subprocess.run(['ffmpeg','-hide_banner','-nostdin','-v','error','-y','-ss',f'{src/30:.9f}','-i',str(path.resolve()),'-map','0:v:0','-an','-vf',vf,'-frames:v',str(frames),'-c:v','libx264','-preset','ultrafast','-crf','16','-threads','2',str(clip)],capture_output=True,timeout=15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if proc.returncode or not clip.is_file():raise RuntimeError('Could not decode tracking discovery sample')
            cap=cv2.VideoCapture(str(clip))
            try:
                ok,first=cap.read()
                if not ok:raise ValueError('Could not decode tracking discovery sample')
                ok,jpg=cv2.imencode('.jpg',first,[cv2.IMWRITE_JPEG_QUALITY,92])
                if not ok:raise ValueError('Could not encode discovery reference')
                image=jpg.tobytes()
                following=None
                if kind=='moving':
                    cap.set(cv2.CAP_PROP_POS_FRAMES,min(6,frames-1));ok,next_frame=cap.read()
                    if ok:
                        ok,jpg=cv2.imencode('.jpg',next_frame,[cv2.IMWRITE_JPEG_QUALITY,92])
                        if ok:following=jpg.tobytes()
            finally:cap.release()
            model=None
            if kind in ('pose','hand'):
                from studio_performer import Performer
                model=Performer(body=kind=='pose',hands=kind=='hand')
                candidates=[dict(region=r['region'],label='Body anchor' if kind=='pose' else 'Hand anchor',score=r['confidence'],features=int(r['valid'].sum())) for r in model.detect(first,kind)][:2]
            else:candidates=propose(image,kind,following)
            if not candidates:return image,[],frames,'No suitable region was found in the reference frame'
            stable=[];deadline=time.monotonic()+15
            def cancel():
                if time.monotonic()>deadline:raise TimeoutError('Tracking discovery screening exceeded its time budget')
            for candidate in candidates:
                try:
                    cancel()
                    if model is not None:
                        from studio_performer import track as performer_track
                        result=performer_track(clip,0,frames/30,candidate['region'],mode=kind,model=model,cancel=cancel)
                        if result['hidden_frames']:continue
                    else:result=track(clip,0,frames/30,candidate['region'],mode='perspective' if kind=='surface' else 'similarity',cancel=cancel)
                    if abs(result['fps']-30)>1e-5 or len(result['frames'])!=frames:continue
                    stable.append({**candidate,'checked_frames':frames,'min_confidence':round(min(r['confidence'] for r in result['frames']),3),'max_error_px':round(max(r['error_px'] for r in result['frames']),3)})
                except ValueError:continue
                except TimeoutError:break
            # Prefer stable, well-distributed candidates with low residual.
            stable.sort(key=lambda r:(-r['score']*r['min_confidence'],r['max_error_px']))
            message='' if stable else 'No proposed region passed the continuous tracking check'
            return image,stable,frames,message
    finally:_DISCOVERY_SLOTS.release()
