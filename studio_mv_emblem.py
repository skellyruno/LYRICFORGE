"""Skelly emblem layer: original artwork, bounded events on the video clock.
No copied reference logo, no rapid repetitive full-screen flashes.
"""
from pathlib import Path
from PIL import Image
import math

MODES={'off','card','dissolve','reveal'}
OPENINGS=MODES|{'late_reveal'}
INKS={'white','original','green','red','gold','alternate','custom','chrome_crimson'}
SOLID_INKS={'white':(235,235,235),'green':(103,189,68),'red':(217,64,67),'gold':(214,177,94)}
ACCENTS={'off','overlay','insert'}

def config(opening='off',punctuation='off',ending='off',ink='white',size='medium',*,hex_color='',ending_seconds=1.2):
    if opening not in OPENINGS or ending not in MODES or punctuation not in ACCENTS or ink not in INKS or size not in ('small','medium','large'):raise ValueError('Invalid emblem treatment')
    if type(ending_seconds) not in (int,float) or not math.isfinite(ending_seconds) or ending_seconds not in (1.2,2,3,5):raise ValueError('Invalid emblem ending duration')
    import re
    if ink=='custom' and not re.fullmatch(r'#[0-9a-fA-F]{6}',hex_color):raise ValueError('Custom emblem color must be #RRGGBB')
    result={'opening':opening,'punctuation':punctuation,'ending':ending,'ink':ink,'size':size}
    if ink=='custom':result['hex_color']=hex_color
    if ending_seconds!=1.2:result['ending_seconds']=ending_seconds
    return result

def schedule(analysis,cuts,duration,fps,settings):
    total=round(duration*fps)
    events=[]
    def add(at,n,mode,role):
        if n>0 and at>=0 and at+n<=total:events.append(dict(at=at,frames=n,mode=mode,role=role))
    n=min(round(1.2*fps),max(1,total//8))
    opening=settings['opening'];opening_at=0;opening_frames=n
    if opening=='late_reveal':
        nearby=[c for c in analysis.get('cues',[]) if 2.0<=c['time']<=3.8 and c['strength']>=.55]
        opening_at=round((max(nearby,key=lambda c:c['strength'])['time'] if nearby else min(3.3,duration/4))*fps)
        opening_frames=min(n,round(.85*fps));opening='reveal'
    if opening!='off':add(opening_at,opening_frames,opening,'opening')
    end_n=min(round(settings.get('ending_seconds',1.2)*fps),max(1,total//3)) if settings.get('ending_seconds',1.2)!=1.2 else n
    if settings['ending']!='off':add(total-end_n,end_n,settings['ending'],'ending')
    if settings['punctuation']!='off':
        boundaries=analysis.get('energy_boundaries',[])
        candidates=[(round(b['time']*fps),abs(b['change'])) for b in boundaries if b['change']>0]
        candidates += [(round(c['start']*fps),.1+float(c.get('energy',0))*.1) for c in cuts if c.get('flash') or c.get('strong')]
        chosen=[]
        for at,_ in sorted(candidates,key=lambda r:(-r[1],r[0])):
            if not max(n,opening_at+opening_frames)+fps<=at<=total-max(n,end_n)-fps:continue
            if any(abs(at-b)<6*fps for b in chosen):continue
            chosen.append(at)
            if len(chosen)>=8:break
        for at in sorted(chosen):
            # A short restrained graphic interruption, not a white strobe.
            add(at,max(3,round(.18*fps)) if settings['punctuation']=='insert' else round(.65*fps),settings['punctuation'],'accent')
    events=sorted(events,key=lambda e:e['at'])
    if settings.get('ink')=='alternate':
        for i,event in enumerate(events):event['ink']='original' if i%2==0 else 'white'
    if settings.get('ink')=='chrome_crimson':
        for event in events:
            event['ink']='chrome';event['finish_ink']='white' if event['role']=='opening' else 'red'
    return events

def variants(ink):
    if ink=='chrome_crimson':return ('chrome','white','red')
    if ink=='alternate':return ('original','white')
    return (ink,)

def artwork(source,folder,width,height,settings=None):
    settings=settings or config()
    if isinstance(source,(list,tuple)):
        if not 1<=len(source)<=4:raise ValueError('Choose one to four emblems')
        result={}
        for i,mark in enumerate(source):
            inks=variants(settings['ink'])
            for ink in inks:
                images=_artwork(mark,folder,width,height,dict(settings,ink=ink),prefix=f'asset{i}-{ink}-')
                result.update({f'{i}:'+ (f'{ink}:' if len(inks)>1 else '')+key:value for key,value in images.items()})
        result['black']=next(value for key,value in result.items() if key.endswith(':black'))
        return result
    if len(variants(settings['ink']))>1:
        result={}
        for ink in variants(settings['ink']):
            images=_artwork(source,folder,width,height,dict(settings,ink=ink),prefix=f'{ink}-')
            result.update({f'{ink}:{key}':value for key,value in images.items()})
        result['black']=result[variants(settings['ink'])[0]+':black']
        return result
    return _artwork(source,folder,width,height,settings)

def _artwork(source,folder,width,height,settings,prefix=''):
    source=Path(source);folder=Path(folder)
    if not source.is_file():raise ValueError('Skelly emblem artwork is missing')
    with Image.open(source) as im:
        im.load();mark=im.convert('RGBA')
    bbox=mark.getbbox()
    if not bbox:raise ValueError('Skelly emblem artwork is empty')
    mark=mark.crop(bbox)
    edge=max(16,round(min(width,height)*{'small':.18,'medium':.27,'large':.38}[settings.get('size','medium')]));mark.thumbnail((edge,edge),Image.Resampling.LANCZOS)
    ink=settings.get('ink','white')
    if ink=='chrome':
        # Stylized metallic luminance bands on the original alpha silhouette.
        from PIL import ImageDraw
        alpha=mark.getchannel('A');mark=Image.new('RGBA',mark.size);draw=ImageDraw.Draw(mark)
        for y in range(mark.height):
            t=y/max(1,mark.height-1);level=round(105+78*(.5+.5*math.cos(t*math.tau*2.1))+.0)
            level=min(235,level+round(44*math.exp(-((t-.31)/.09)**2)))
            draw.line((0,y,mark.width-1,y),fill=(max(0,level-9),level,min(255,level+12),255))
        mark.putalpha(alpha)
    elif ink in SOLID_INKS or ink=='custom':
        rgb=tuple(bytes.fromhex(settings['hex_color'][1:])) if ink=='custom' else SOLID_INKS[ink]
        alpha=mark.getchannel('A');mark=Image.new('RGBA',mark.size,(*rgb,0));mark.putalpha(alpha)
    # Preserve the authored logo pixels; do not copy the reference emblem or
    # replace the artwork with a generated glyph.
    pos=((width-mark.width)//2,(height-mark.height)//2)
    for name,bg,opacity in [('card',(4,5,5,255),1.),('overlay',(0,0,0,0),.72),('insert',(0,0,0,0),.48),('reveal',(0,0,0,0),1.)]:
        image=Image.new('RGBA',(width,height),bg);m=mark.copy()
        if opacity<1:m.putalpha(m.getchannel('A').point(lambda a:round(a*opacity)))
        image.alpha_composite(m,pos);image.save(folder/('mv-emblem-'+prefix+name+'.png'))
    Image.new('RGBA',(width,height),(4,5,5,255)).save(folder/('mv-emblem-'+prefix+'black.png'))
    return {name:folder/('mv-emblem-'+prefix+name+'.png') for name in ('card','overlay','insert','reveal','black')}

def graph(args,parts,video,events,images,fps,first_input):
    if not events:return video
    if len(events)>10:raise ValueError('Too many emblem events')
    index=first_input
    event_ink=None;event_asset=None;finish_ink=None
    def overlay(video,key,at,n,fade_in=0,fade_out=0):
        nonlocal index
        label=f'em{index}';out=f'emv{index}'
        asset_key=f'{event_ink}:{key}' if event_ink and key!='black' else key
        if event_asset is not None and key!='black':asset_key=f'{event_asset}:{asset_key}'
        args.extend(['-loop','1','-framerate',str(fps),'-i',str(images[asset_key])])
        if finish_ink and key!='black':
            final_key=f'{finish_ink}:{key}'
            if event_asset is not None:final_key=f'{event_asset}:{final_key}'
            args.extend(['-loop','1','-framerate',str(fps),'-i',str(images[final_key])])
            first=f'emfirst{index}';last=f'emlast{index}';mix=f'emmix{index}'
            parts.append(f'[{index}:v]format=gbrap,trim=end_frame={n},setpts=PTS-STARTPTS[{first}]')
            parts.append(f'[{index+1}:v]format=gbrap,trim=end_frame={n},setpts=PTS-STARTPTS[{last}]')
            start=max(0,n//4);span=max(1,n//2)
            parts.append(f"[{first}][{last}]blend=all_expr='A+(B-A)*min(1,max(0,(N-{start})/{span}))':shortest=1[{mix}]")
            chain=f'[{mix}]format=rgba';index+=1
        else:chain=f'[{index}:v]format=rgba,trim=end_frame={n},setpts=PTS-STARTPTS'
        if fade_in:chain+=f',fade=t=in:s=0:n={fade_in}:alpha=1'
        if fade_out:chain+=f',fade=t=out:s={n-fade_out}:n={fade_out}:alpha=1'
        parts.append(chain+f',setpts=PTS+{at}/{fps}/TB[{label}]')
        parts.append(f'[{video}][{label}]overlay=eof_action=pass:repeatlast=0:enable=gte(t\\,{at}/{fps})*lt(t\\,{at+n}/{fps})[{out}]')
        index+=1
        return out
    for e in events:
        event_ink=e.get('ink');event_asset=e.get('asset');finish_ink=e.get('finish_ink')
        n,at,mode=e['frames'],e['at'],e['mode']
        fade=max(1,min(round(.18*fps),n//3))
        if mode=='reveal':
            # The black background clears first, with the independent mark
            # continuing over moving footage. Both share the original clock.
            if e['role']=='ending':
                video=overlay(video,'black',at,n,fade_in=max(1,n//2))
                video=overlay(video,'reveal',at,n,fade_in=fade)
            else:
                video=overlay(video,'black',at,n,fade_out=max(1,n*2//3))
                video=overlay(video,'reveal',at,n,fade_out=fade)
        elif mode in ('overlay','dissolve'):video=overlay(video,'overlay',at,n,fade_in=fade,fade_out=fade)
        else:video=overlay(video,mode,at,n)
    return video

def sanitize_upload(source,destination):
    """Decode/re-encode untrusted PNG with a bounded pixel count and alpha."""
    try:
        with Image.open(source) as im:
            if im.format!='PNG' or getattr(im,'n_frames',1)!=1 or min(im.size)<8 or max(im.size)>2048 or im.width*im.height>4_194_304:
                raise ValueError('Use a single transparent PNG, 8–2048 pixels per side')
            mark=im.convert('RGBA')
            alpha=mark.getchannel('A')
            lo,hi=alpha.getextrema()
            if lo==255 or hi==0:raise ValueError('Emblem must have a transparent background and visible artwork')
            mark.save(destination,format='PNG')
    except Image.DecompressionBombError as exc:raise ValueError('Emblem dimensions exceed the limit') from exc
