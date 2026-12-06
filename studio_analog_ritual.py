"""Reviewable Analog Ritual picture treatment, fixed 30 fps timeline clock.
Original procedural film textures. No external assets, client filter expressions,
identity inference or changes to audio. Existing projects remain opt-out.
"""
import math
import subprocess
from pathlib import Path
import numpy as np
from studio_media_probe import stamp
from studio_analog_optics import animate, spread, crop_center

KINDS={'mirror-left','mirror-right','diptych','echo','burn','leader'}
MAX_FRAMES=18000
MAX_EVENTS=24


def protected(state):
    return [(x['at'],x['at']+x['length']) for x in state['layers']
            if x['kind'] in ('title','tracked','participant','editorial') or x['id'].startswith('ritual-emblem-')]+[
            (x['at']-x['half'],x['at']+x['half']) for x in state['transitions']]


def overlap(a,b,spans):return any(a<d and c<b for c,d in spans)


def validate(value,total):
    if not isinstance(value,dict) or set(value)!={'strength','seed','matte','events'}:
        raise ValueError('Invalid Analog Ritual treatment')
    strength=value['strength'];seed=value['seed'];matte=value['matte'];events=value['events']
    if type(strength) not in (int,float) or not math.isfinite(strength) or not .1<=strength<=1:
        raise ValueError('Analog strength must be 0.1–1')
    if type(seed) is not int or not 0<=seed<=999999 or type(matte) is not bool:
        raise ValueError('Invalid Analog Ritual options')
    if not 1<=total<=MAX_FRAMES or not isinstance(events,list) or len(events)>MAX_EVENTS:
        raise ValueError('Analog Ritual supports up to ten minutes and 24 optical events')
    out=[];last=0;optical=-240;busy=0
    for row in events:
        if not isinstance(row,dict) or not {'kind','at','length'}<=set(row) or set(row)-{'kind','at','length','anchor'} or row['kind'] not in KINDS:
            raise ValueError('Invalid optical event')
        a,n=row['at'],row['length'];flash=row['kind'] in ('burn','leader')
        if type(a) is not int or type(n) is not int or not last<=a<a+n<=total or not (12<=n<=24 if flash else 24<=n<=120):
            raise ValueError('Optical events must be bounded and nonoverlapping')
        if flash and a-optical<240:raise ValueError('Separate optical transitions by at least eight seconds')
        if flash:optical=a
        if 'anchor' in row:
            anchor=row['anchor']
            if not row['kind'].startswith('mirror-') or type(anchor) not in (int,float) or not math.isfinite(anchor) or not .25<=anchor<=.75:
                raise ValueError('Mirror crop center must be 0.25–0.75')
        last=a+n;busy+=n;out.append(dict(row))
    if busy>max(24,total//3):raise ValueError('Optical events exceed density budget')
    return {'strength':float(strength),'seed':seed,'matte':matte,'events':out}


def analyze_samples(frames):
    """10fps sampled discontinuities: return-to-prior flash vs persistent cut.
    This is advisory evidence, not a semantic shot detector.
    """
    frames=np.asarray(frames)
    if frames.dtype!=np.uint8 or frames.ndim!=4 or frames.shape[1:]!=(54,96,3) or not 1<=len(frames)<=6001:raise ValueError('Invalid visual rhythm samples')
    # Exclude common letterbox bands. Bound temporary difference allocations.
    x=frames[:,10:44].astype(np.float32)/255;g=x@np.array([.2126,.7152,.0722],np.float32)
    d=np.concatenate([np.mean(np.abs(x[i:min(i+128,len(x)-1)]-x[i+1:min(i+128,len(x)-1)+1]),axis=(1,2,3)) for i in range(0,len(x)-1,128)]) if len(x)>1 else np.empty(0)
    threshold=max(.065,min(.15,float(np.percentile(d,85))*2.8)) if len(d) else .065
    cuts=[];flashes=[];skip=-1
    for i in range(1,len(x)):
        if i<=skip or d[i-1]<threshold:continue
        returned=next((j for j in range(i+1,min(i+3,len(x))) if np.mean(np.abs(x[j]-x[i-1]))<threshold*.42),None)
        if returned is not None:flashes.append(i*3);skip=returned
        else:cuts.append(i*3);skip=i+1
    symmetry=np.mean(np.abs(g-g[:,:,::-1]),axis=(1,2))/np.maximum(g.std(axis=(1,2)),.025)
    symmetric=(symmetry<.15)&(g.std(axis=(1,2))>.035)
    edges=np.flatnonzero(np.diff(np.r_[False,symmetric,False].astype(np.int8)))
    from studio_analog_motion import residual_motion
    motion,valid,compensated=residual_motion(g,cuts,flashes)
    # Horizontal motion center is a composition cue, never a person detector.
    anchors=[];motion_windows=[]
    for start in range(0,len(motion),10):
        mask=valid[start:start+10]
        if mask.sum()<5:continue
        v=motion[start:start+10][mask].mean(axis=0);v=np.maximum(v-np.median(v),0);mass=float(v.sum())
        if mass>.10:
            block=g[start:start+10];dark=np.maximum(np.median(block,axis=(1,2))[:,None,None]-block,0)**2;dark=dark.mean(axis=(0,1))
            # Style-specific silhouette preference, not an inferred subject mask.
            if dark.sum()>.025:
                v=v*(.35+.65*dark/max(1e-6,float(dark.max())))
                center=.5*float((v@np.linspace(0,1,len(v)))/max(1e-6,v.sum()))+.5*float((dark@np.linspace(0,1,len(dark)))/dark.sum())
            else:center=float((v@np.linspace(0,1,len(v)))/mass)
            anchors.append([start*3,round(float(np.clip(center,.25,.75)),3)])
            mass=float(v.sum())
            if mass>.05:
                cdf=np.cumsum(v)/mass
                lo,hi=(float(np.searchsorted(cdf,q))/(len(v)-1) for q in (.08,.92))
                motion_windows.append([start*3,round(lo,3),round(hi,3)])
    return {'anchors':anchors,'motion_windows':motion_windows,'cuts':cuts,'flashes':flashes,'mirrors':[[int(a*3),int(b*3)] for a,b in edges.reshape(-1,2) if b-a>=5],
            'samples':len(x),'camera_compensated_pairs':compensated,'threshold':round(threshold,4)}


def scan(state,assets):
    total=state['base']['frames'];pieces=state['base']['pieces']
    if total>MAX_FRAMES or len(pieces)>32:raise ValueError('Visual rhythm review supports ten minutes and 32 base pieces')
    from studio_visual_review_plan import visible_ranges
    visual=[x for x in state['layers'] if x['kind']=='visual']
    def interval(x):return x['at'],x['at']+x['length']
    segments=[];cursor=0
    for p in pieces:
        n=p['length']
        for a,b in visible_ranges(cursor,cursor+n,[interval(x) for x in visual]):
            segments.append((a,b,p['asset'],p['start']+a-cursor))
        cursor+=n
    for i,x in enumerate(visual):
        for a,b in visible_ranges(x['at'],x['at']+x['length'],[interval(y) for y in visual[i+1:]]):
            segments.append((a,b,x['asset'],x['offset']+a-x['at']))
    if len(segments)>32:raise ValueError('Visual rhythm review supports 32 visible picture ranges')
    out={'cuts':[],'flashes':[],'mirrors':[],'anchors':[],'motion_windows':[],'samples':0,'camera_compensated_pairs':0}
    for cursor,end,key,offset in sorted(segments):
        path=Path(assets[key]['path']);version=stamp(path);n=end-cursor
        if cursor:out['cuts'].append(cursor)
        if n<3:continue
        try:raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-threads','1','-ss',f"{offset/30:.9f}",'-i',str(path),'-t',f'{n/30:.9f}', '-an','-vf','fps=10,scale=96:54:force_original_aspect_ratio=decrease,pad=96:54:(ow-iw)/2:(oh-ih)/2','-pix_fmt','rgb24','-threads','1','-f','rawvideo','-'],timeout=90)
        except (OSError,subprocess.SubprocessError) as exc:raise ValueError('Visual rhythm decode failed') from exc
        if stamp(path)!=version:raise ValueError('Picture changed during visual rhythm review')
        if len(raw)%(96*54*3) or abs(len(raw)//(96*54*3)-math.ceil(n/3))>1:raise ValueError('Unexpected visual sample coverage')
        if raw:
            r=analyze_samples(np.frombuffer(raw,np.uint8).reshape(-1,54,96,3));out['samples']+=r['samples'];out['camera_compensated_pairs']+=r['camera_compensated_pairs']
            out['anchors'] += [[cursor+t,x] for t,x in r['anchors'] if t<n]
            out['motion_windows'] += [[cursor+t,lo,hi] for t,lo,hi in r['motion_windows'] if t<n]
            out['cuts'] += [cursor+x for x in r['cuts'] if x<n]
            out['flashes'] += [cursor+x for x in r['flashes'] if x<n]
            out['mirrors'] += [[cursor+a,cursor+min(b,n)] for a,b in r['mirrors'] if a<n]
    out['cuts']=sorted({a for a in out['cuts'] if 0<a<total});return out


def propose(state,analysis,*,strength=.65,seed=13,matte=True,beats=(),outro=None):
    total=state['base']['frames'];cfg=validate({'strength':strength,'seed':seed,'matte':matte,'events':[]},total)
    safe=protected(state);existing=analysis.get('mirrors',[]);flashes=analysis.get('flashes',[])
    cuts=sorted({0,total,*analysis['cuts']});events=[];last=-240;busy=0;limit=max(24,total//3)
    # Keep the last 10% spacious. Branding windows are suggestions, never insert a logo unasked.
    if outro is None:outro=min(360,max(0,total//10))
    if type(outro) is not int or not 0<=outro<=min(3600,total//2):raise ValueError('Outro must fit within half the film and two minutes')
    end=total-outro
    def add(kind,a,n):
        nonlocal busy
        if len(events)>=MAX_EVENTS or a<0 or a+n>end or busy+n>limit or overlap(a,a+n,safe+[(x['at'],x['at']+x['length']) for x in events]):return False
        events.append({'kind':kind,'at':a,'length':n});busy+=n;return True
    optical_count=0;optical_starts=[]
    # Already edited/flash-heavy passages need breathing room. This density
    # guard uses the measured source, not a fixed beat grid.
    def dense(a):
        return sum(abs(a-v)<90 for v in cuts[1:-1])+2*sum(abs(a-v)<90 for v in flashes)>=5
    eligible=[(a,i) for i,a in enumerate(cuts[1:-1]) if 24<=a<=end-8 and not dense(a) and not any(abs(a-f)<24 for f in flashes)]
    for a,i in spread(eligible,0,end):
        if optical_count>=8:break
        if any(abs(a-v)<240 for v in optical_starts):continue
        if add('leader' if (i+seed)%3==0 else 'burn',a-8,16):optical_starts.append(a);optical_count+=1
    # Long static performances still get an occasional accent; no beat obligation.
    spans=[(start,min(start+240,b)) for a,b in zip(cuts,cuts[1:]) for start in range(a,b,240)]
    composition_count=0;composition_starts=[]
    for a,b in spread([(a,min(b,end)) for a,b in spans if a<end],0,end):
        if b-a<48:continue
        start=max(45,a+12);n=min(75,b-start-8)
        if n<24 or dense(start+n//2) or any(abs(start-v)<180 for v in composition_starts) or overlap(start,start+n,existing) or any(abs(start-x['at'])<45 for x in events):continue
        kind=('mirror-left','echo','mirror-right')[(composition_count+seed)%3]
        center=crop_center(analysis.get('motion_windows',[]),start,start+n)
        if kind.startswith('mirror-') and center is None:kind='diptych'
        if add(kind,start,n):
            composition_count+=1;composition_starts.append(start)
            if kind.startswith('mirror-'):events[-1]['anchor']=center
        if composition_count>=10:break
    events.sort(key=lambda x:x['at']);cfg['events']=events;validate(cfg,total)
    close=max(0,total-min(240,max(45,total//12)))
    windows=[{'role':'opening','at':0,'length':min(60,total)}]
    middle=[r for r in events if r['kind'] in ('burn','leader') and total*.25<=r['at']<=total*.65 and r['at']+36<end]
    if middle:
        cue=min(middle,key=lambda r:abs(r['at']-total*.5));windows.append({'role':'transition','at':max(0,cue['at']-8),'length':36})
    windows.append({'role':'closing','at':close,'length':total-close})
    return {'treatment':cfg,'visual':analysis,'beat_near_cuts':sum(any(abs(a-b)<=3 for b in beats) for a in analysis['cuts']) if beats else None,
            'outro_frames':outro,'branding_windows':windows,
            'notice':'Visual timing is independent of beat timing. Visible source ranges, not rendered camera/effect changes; no person localization. Existing protected graphics remain unchanged. Branding windows require an authored title or emblem.'}


def plate(kind,seed,path):
    """Seeded original optical material, low-resolution art scaled at render."""
    from PIL import Image,ImageDraw,ImageFont
    rng=np.random.default_rng(seed);w,h=640,360;yy,xx=np.mgrid[0:h,0:w]
    if kind=='burn':
        edge=rng.choice([0,w]);a=np.exp(-((xx-edge)/(w*.39))**2-((yy-h*.45)/(h*.75))**2)
        rgb=np.stack([np.full_like(a,251),np.full_like(a,209),np.full_like(a,148),a*185],axis=2)
    else:
        a=np.clip(1-((xx-w*.5)/(w*.74))**2-((yy-h*.5)/(h*.85))**2,0,1)
        rgb=np.stack([np.full_like(a,231),np.full_like(a,218),np.full_like(a,182),a*220],axis=2)
    im=Image.fromarray(np.uint8(rgb),'RGBA');d=ImageDraw.Draw(im)
    for _ in range(9):
        x=int(rng.integers(15,w-15));y=int(rng.integers(0,h//2));d.line([(x,y),(x+int(rng.integers(-8,9)),h-int(rng.integers(0,h//3)))],fill=(38,27,21,55),width=1)
    for _ in range(40):
        x=int(rng.integers(w));y=int(rng.integers(h));d.ellipse((x,y,x+1,y+1),fill=(25,23,20,75))
    if kind=='leader':
        d.ellipse((w//2-110,h//2-110,w//2+110,h//2+110),outline=(43,37,28,100),width=2)
        d.line((w//2,30,w//2,h-30),fill=(45,40,32,60),width=1)
        try:font=ImageFont.truetype('DejaVuSans.ttf',115)
        except OSError:font=ImageFont.load_default()
        d.text((w//2,h//2),str(seed%9+1),font=font,anchor='mm',fill=(30,27,23,150))
    im.save(path)


def graph(state,video,idx,width,height,tmp):
    """Append original optical finish to the composited picture, before captions."""
    cfg=validate(state['analog_ritual'],state['base']['frames']);s=cfg['strength'];safe=protected(state)
    events=[r for r in cfg['events'] if not overlap(r['at'],r['at']+r['length'],safe)]
    parts=[];args=[];current=video;counter=0
    def step(filters):
        nonlocal current,counter
        label=f'ar{counter}';counter+=1;parts.append(f'[{current}]{filters}[{label}]');current=label
    def enabled(rows):return '+'.join(f'gte(n,{a})*lt(n,{b})' for a,b in rows) or '0'
    guard="enable='not("+enabled(safe)+")'"
    if width%4 or height%2 or width*height>1920*1080:raise ValueError('Analog Ritual requires a multiple-of-four width and supports up to 1080p picture area')
    step('settb=1/30,setpts=N,format=yuv420p')
    original=None
    if safe:
        original='ar_original';label=f'ar{counter}';counter+=1;parts.append(f'[{current}]split[{original}][{label}]');current=label
    step(f"eq=contrast={1+.08*s:.4f}:brightness={-.012*s:.4f}:saturation={1-.36*s:.4f}:{guard}")
    step(f"colorbalance=rs={-.045*s:.4f}:gs={.025*s:.4f}:bs={.055*s:.4f}:rm={-.02*s:.4f}:gm={.018*s:.4f}:pl=1:{guard}")
    # A full central crop is duplicated, not a half-face cut at the seam.
    # At most five quantized crop centers keep the number of graph branches bounded.
    mirrors=[r for r in events if r['kind'].startswith('mirror-')]
    if mirrors:
        half=width//2;expr='0'
        # A single crop branch for all center/side variations, evaluated on the
        # canonical frame clock. Avoid reprocessing every frame for each group.
        for r in reversed(mirrors):
            center=round(r.get('anchor',.5)*8)/8
            x=max(0,min(width-half,round(width*(center-.25)/2)*2))
            expr=f'if(gte(n,{r["at"]})*lt(n,{r["at"]+r["length"]}),{x},{expr})'
        spans=[(r['at'],r['at']+r['length']) for r in mirrors]
        right=[(r['at'],r['at']+r['length']) for r in mirrors if r['kind']=='mirror-right']
        a,b,c,d,e=(f'arm{counter}{k}' for k in 'abcde');label=f'ar{counter}';counter+=1
        parts += [f'[{current}]split[{a}][{b}]',f"[{b}]crop={half}:{height}:x='{expr}':y=0,hflip=enable='{enabled(right)}',split[{c}][{d}]",f'[{d}]hflip[{e}]']
        pair=f'armp{counter}';parts += [f'[{c}][{e}]hstack=inputs=2[{pair}]',f"[{a}][{pair}]overlay=shortest=1:enable='{enabled(spans)}'[{label}]"]
        current=label
    diptychs=[(r['at'],r['at']+r['length']) for r in events if r['kind']=='diptych']
    if diptychs:
        a,b,c,d,e=(f'ard{counter}{k}' for k in 'abcde');label=f'ar{counter}';counter+=1
        half=width//2
        parts += [f'[{current}]split[{a}][{b}]',f'[{b}]scale={half}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={half}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,split[{c}][{d}]',f'[{d}]hflip[{e}]']
        pair=f'ardp{counter}';parts += [f'[{c}][{e}]hstack=inputs=2[{pair}]',f"[{a}][{pair}]overlay=shortest=1:enable='{enabled(diptychs)}'[{label}]"]
        current=label
    echoes=[(r['at'],r['at']+r['length']) for r in events if r['kind']=='echo']
    if echoes:
        # tmix's internal timeline bypass can return the oldest buffered
        # frame and corrupt content timing. Always run it on a separate
        # branch; select the mixed picture on the canonical output clock.
        a,b,c=(f'are{counter}{k}' for k in 'abc');label=f'ar{counter}';counter+=1
        parts += [f'[{current}]split[{a}][{b}]',
                  f"[{b}]tmix=frames=13:weights='0.45 0 0 0 0 0 0.8 0 0 0 0 0 3',settb=1/30,setpts=N[{c}]",
                  f"[{a}][{c}]overlay=shortest=1:enable='{enabled(echoes)}'[{label}]"]
        current=label
    # Bright-pass halation: subtle screen glow, not a full-frame fog layer.
    a,b,c=(f'arh{counter}{k}' for k in 'abc');label=f'ar{counter}';counter+=1
    parts += [f'[{current}]format=gbrp,split[{a}][{b}]',f"[{b}]scale={max(16,width//4)}:{max(16,height//4)}:flags=area,lutrgb=r='max(val-155,0)*2':g='max(val-165,0)*2':b='max(val-180,0)*2',gblur=sigma={max(.6,min(10,height/100)/4):.3f},scale={width}:{height}:flags=bilinear[{c}]",f"[{a}][{c}]blend=all_mode=screen:all_opacity={.16*s:.4f}:shortest=1:{guard}[{label}]"]
    current=label;step(f"format=yuv420p,noise=c0s={max(1,round(6*s))}:c0f=t+u:c0_seed={cfg['seed']}:{guard}")
    for i,r in enumerate(events):
        if r['kind'] not in ('burn','leader'):continue
        n=r['length'];path=animate(r['kind'],cfg['seed']+i,n,tmp/f'analog-{i}');at=r['at'];label=f'ar{counter}';counter+=1;tex=f'art{i}'
        args += ['-framerate','30','-start_number','0','-i',str(path)]
        parts += [f'[{idx}:v]scale={width}:{height},format=rgba,colorchannelmixer=aa={s:.4f},trim=end_frame={n},settb=1/30,setpts=N,fade=t=in:s=0:n=4:alpha=1,fade=t=out:s={n-4}:n=4:alpha=1,setpts=PTS+{at}[{tex}]',
                  f"[{current}][{tex}]overlay=eof_action=pass:repeatlast=0:enable='gte(n,{at})*lt(n,{at+n})'[{label}]"]
        current=label;idx+=1
    if original:
        label=f'ar{counter}';counter+=1;parts.append(f"[{original}][{current}]overlay=shortest=1:{guard}[{label}]");current=label
    bars=0
    # Existing overlays are never obscured by an unexpected new matte.
    if cfg['matte'] and width>height and not any(x['kind'] in ('title','tracked','participant','editorial') or x['id'].startswith('ritual-emblem-') for x in state['layers']):
        bars=max(0,round((height-width/2.82)/4)*2)
        if bars:step(f'drawbox=x=0:y=0:w=iw:h={bars}:color=black:t=fill,drawbox=x=0:y=ih-{bars}:w=iw:h={bars}:color=black:t=fill')
    return args,parts,current,{'profile':'analog_ritual','applied_events':events,'protected_events':len(cfg['events'])-len(events),'animated_optical_events':sum(r['kind'] in ('burn','leader') for r in events),'matte_pixels':bars,'matte_suppressed':bool(cfg['matte'] and width>height and not bars and width/height<2.82)}
