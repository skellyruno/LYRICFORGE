"""Skelly emblem layer: original artwork, bounded events on the video clock.
No copied reference logo, no rapid repetitive full-screen flashes.
"""
from pathlib import Path
from PIL import Image
import math

MODES={'off','card','dissolve','reveal'}
OPENINGS=MODES|{'late_reveal'}
INKS={'white','original','green','red','gold','alternate'}
SOLID_INKS={'white':(235,235,235),'green':(103,189,68),'red':(217,64,67),'gold':(214,177,94)}
ACCENTS={'off','overlay','insert'}

def config(opening='off',punctuation='off',ending='off',ink='white',size='medium'):
    if opening not in OPENINGS or ending not in MODES or punctuation not in ACCENTS or ink not in INKS or size not in ('small','medium','large'):raise ValueError('Invalid emblem treatment')
    return {'opening':opening,'punctuation':punctuation,'ending':ending,'ink':ink,'size':size}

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
    if settings['ending']!='off':add(total-n,n,settings['ending'],'ending')
    if settings['punctuation']!='off':
        boundaries=analysis.get('energy_boundaries',[])
        candidates=[(round(b['time']*fps),abs(b['change'])) for b in boundaries if b['change']>0]
        candidates += [(round(c['start']*fps),.1+float(c.get('energy',0))*.1) for c in cuts if c.get('flash') or c.get('strong')]
        chosen=[]
        for at,_ in sorted(candidates,key=lambda r:(-r[1],r[0])):
            if not max(n,opening_at+opening_frames)+fps<=at<=total-n-fps:continue
            if any(abs(at-b)<6*fps for b in chosen):continue
            chosen.append(at)
            if len(chosen)>=8:break
        for at in sorted(chosen):
            # A short restrained graphic interruption, not a white strobe.
            add(at,max(3,round(.18*fps)) if settings['punctuation']=='insert' else round(.65*fps),settings['punctuation'],'accent')
    events=sorted(events,key=lambda e:e['at'])
    if settings.get('ink')=='alternate':
        for i,event in enumerate(events):event['ink']='original' if i%2==0 else 'white'
    return events

def artwork(source,folder,width,height,settings=None):
    settings=settings or config()
    if settings.get('ink')=='alternate':
        result={}
        for ink in ('original','white'):
            images=_artwork(source,folder,width,height,dict(settings,ink=ink),prefix=f'{ink}-')
            result.update({f'{ink}:{key}':value for key,value in images.items()})
        result['black']=result['original:black']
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
    if ink in SOLID_INKS:
        alpha=mark.getchannel('A');mark=Image.new('RGBA',mark.size,(*SOLID_INKS[ink],0));mark.putalpha(alpha)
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
    event_ink=None
    def overlay(video,key,at,n,fade_in=0,fade_out=0):
        nonlocal index
        label=f'em{index}';out=f'emv{index}'
        asset_key=f'{event_ink}:{key}' if event_ink and key!='black' else key
        args.extend(['-loop','1','-framerate',str(fps),'-i',str(images[asset_key])])
        chain=f'[{index}:v]format=rgba,trim=end_frame={n},setpts=PTS-STARTPTS'
        if fade_in:chain+=f',fade=t=in:s=0:n={fade_in}:alpha=1'
        if fade_out:chain+=f',fade=t=out:s={n-fade_out}:n={fade_out}:alpha=1'
        parts.append(chain+f',setpts=PTS+{at}/{fps}/TB[{label}]')
        parts.append(f'[{video}][{label}]overlay=eof_action=pass:repeatlast=0:enable=gte(t\\,{at}/{fps})*lt(t\\,{at+n}/{fps})[{out}]')
        index+=1
        return out
    for e in events:
        event_ink=e.get('ink')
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
