"""Skelly emblem layer: original artwork, bounded events on the video clock.
No copied reference logo, no rapid repetitive full-screen flashes.
"""
from pathlib import Path
from PIL import Image
import math

MODES={'off','card','dissolve'}
ACCENTS={'off','overlay','insert'}

def config(opening='off',punctuation='off',ending='off'):
    if opening not in MODES or ending not in MODES or punctuation not in ACCENTS:raise ValueError('Invalid emblem treatment')
    return {'opening':opening,'punctuation':punctuation,'ending':ending}

def schedule(analysis,cuts,duration,fps,settings):
    total=round(duration*fps)
    events=[]
    def add(at,n,mode,role):
        if n>0 and at>=0 and at+n<=total:events.append(dict(at=at,frames=n,mode=mode,role=role))
    n=min(round(1.2*fps),max(1,total//8))
    if settings['opening']!='off':add(0,n,settings['opening'],'opening')
    if settings['ending']!='off':add(total-n,n,settings['ending'],'ending')
    if settings['punctuation']!='off':
        boundaries=analysis.get('energy_boundaries',[])
        candidates=[(round(b['time']*fps),abs(b['change'])) for b in boundaries if b['change']>0]
        candidates += [(round(c['start']*fps),.1+float(c.get('energy',0))*.1) for c in cuts if c.get('flash') or c.get('strong')]
        chosen=[]
        for at,_ in sorted(candidates,key=lambda r:(-r[1],r[0])):
            if not n+fps<=at<=total-n-fps:continue
            if any(abs(at-b)<6*fps for b in chosen):continue
            chosen.append(at)
            if len(chosen)>=8:break
        for at in sorted(chosen):
            # A short restrained graphic interruption, not a white strobe.
            add(at,max(3,round(.18*fps)) if settings['punctuation']=='insert' else round(.65*fps),settings['punctuation'],'accent')
    return sorted(events,key=lambda e:e['at'])

def artwork(source,folder,width,height):
    source=Path(source);folder=Path(folder)
    if not source.is_file():raise ValueError('Skelly emblem artwork is missing')
    with Image.open(source) as im:
        im.load();mark=im.convert('RGBA')
    bbox=mark.getbbox()
    if not bbox:raise ValueError('Skelly emblem artwork is empty')
    mark=mark.crop(bbox)
    edge=max(16,round(min(width,height)*.27));mark.thumbnail((edge,edge),Image.Resampling.LANCZOS)
    # Preserve the authored logo pixels; do not copy the reference emblem or
    # replace the artwork with a generated glyph.
    pos=((width-mark.width)//2,(height-mark.height)//2)
    for name,bg,opacity in [('card',(4,5,5,255),1.),('overlay',(0,0,0,0),.72),('insert',(0,0,0,0),.48)]:
        image=Image.new('RGBA',(width,height),bg);m=mark.copy()
        if opacity<1:m.putalpha(m.getchannel('A').point(lambda a:round(a*opacity)))
        image.alpha_composite(m,pos);image.save(folder/('mv-emblem-'+name+'.png'))
    return {name:folder/('mv-emblem-'+name+'.png') for name in ('card','overlay','insert')}

def graph(args,parts,video,events,images,fps,first_input):
    if not events:return video
    if len(events)>10:raise ValueError('Too many emblem events')
    for i,e in enumerate(events):
        n,at,mode=e['frames'],e['at'],e['mode'];label=f'em{i}';out=f'emv{i}'
        key='card' if mode=='card' else 'insert' if mode=='insert' else 'overlay'
        args+=['-loop','1','-framerate',str(fps),'-i',str(images[key])]
        chain=f'[{first_input+i}:v]format=rgba,trim=end_frame={n},setpts=PTS-STARTPTS'
        if mode in ('overlay','dissolve'):
            fade=max(1,min(round(.18*fps),n//3))
            chain+=f',fade=t=in:s=0:n={fade}:alpha=1,fade=t=out:s={n-fade}:n={fade}:alpha=1'
        parts.append(chain+f',setpts=PTS+{at}/{fps}/TB[{label}]')
        parts.append(f'[{video}][{label}]overlay=eof_action=pass:repeatlast=0:enable=gte(t\\,{at}/{fps})*lt(t\\,{at+n}/{fps})[{out}]')
        video=out
    return video
