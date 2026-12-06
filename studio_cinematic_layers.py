"""Reusable, bounded cinematic picture curves and title cards for Sequence Studio.
All camera keys use absolute source-frame coordinates, not timeline coordinates.
Never accept FFmpeg expressions, paths, or font names from project data.
"""
import math
from pathlib import Path

COLORS={'ivory':(232,225,211,255),'gold':(191,152,98,255),'white':(255,255,255,255)}

def number(x,lo,hi):
    if type(x) not in (float,int) or not math.isfinite(x) or not lo<=x<=hi:raise ValueError('Invalid cinematic numeric value')
    return float(x)

def camera(value, source_frames):
    if not isinstance(value,list) or not 2<=len(value)<=8:raise ValueError('Camera requires 2–8 source-frame keys')
    out=[];last=-1
    for k in value:
        if not isinstance(k,dict) or set(k)!={'frame','zoom','x','y','ease'}:raise ValueError('Invalid camera key')
        f=k['frame'];ease=k['ease']
        if type(f) is not int or not last<f<source_frames or ease not in ('linear','smooth','hold'):raise ValueError('Camera keys must be ordered and inside source media')
        out.append({'frame':f,'zoom':number(k['zoom'],1,2.5),'x':number(k['x'],0,1),'y':number(k['y'],0,1),'ease':ease});last=f
    return out

def sample(keys, frame):
    if frame<=keys[0]['frame']:return tuple(keys[0][k] for k in ('zoom','x','y'))
    for a,b in zip(keys,keys[1:]):
        if frame<b['frame']:
            p=(frame-a['frame'])/(b['frame']-a['frame']);p=p*p*(3-2*p) if a['ease']=='smooth' else 0 if a['ease']=='hold' else p
            return tuple(a[k]+(b[k]-a[k])*p for k in ('zoom','x','y'))
    return tuple(keys[-1][k] for k in ('zoom','x','y'))

def _expr(keys,k,offset):
    def n(x):return format(float(x),'.9g')
    clock=f'(on+{offset})';e=n(keys[-1][k])
    for a,b in reversed(list(zip(keys,keys[1:]))):
        p=f'clip(({clock}-{a["frame"]})/{b["frame"]-a["frame"]},0,1)'
        if a['ease']=='smooth':p=f'({p}*{p}*(3-2*{p}))'
        elif a['ease']=='hold':p='0'
        e=f'if(lt({clock},{b["frame"]}),{n(a[k])}+({n(b[k]-a[k])})*{p},{e})'
    return e

def camera_filter(keys,offset,width,height):
    # 2x raster sampling reduces integer-crop shimmer. Bound UHD work.
    scale=2 if width*height<=1920*1080 else 1
    w,h=width*scale,height*scale
    z,x,y=(_expr(keys,k,offset) for k in ('zoom','x','y'))
    return (f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,'
            f"zoompan=z='{z}':x='clip(iw*({x})-iw/zoom/2,0,iw-iw/zoom)':y='clip(ih*({y})-ih/zoom/2,0,ih-ih/zoom)':d=1:s={width}x{height}:fps=30")

def title(value):
    if not isinstance(value,dict) or set(value)!={'text','x','y','size','color','style'}:raise ValueError('Invalid title fields')
    t=value['text']
    if not isinstance(t,str) or not t.strip() or len(t)>180 or len(t.split('\n'))>3 or any(ord(c)<32 and c!='\n' for c in t):raise ValueError('Title must contain 1–3 lines, up to 180 characters')
    if not isinstance(value['color'],str) or value['color'] not in COLORS or value['style'] not in ('serif','sans','editorial'):raise ValueError('Invalid title style')
    return {'text':t,'x':number(value['x'],.08,.92),'y':number(value['y'],.08,.92),'size':number(value['size'],.015,.12),'color':value['color'],'style':value['style']}

def title_plate(value,width,height,path):
    from PIL import Image,ImageDraw,ImageFont
    v=title(value);size=max(10,round(height*v['size'])); names=('DejaVuSerif.ttf','times.ttf','georgia.ttf') if v['style']!='sans' else ('DejaVuSans.ttf','arial.ttf')
    def font(size):
        for name in names:
            try:return ImageFont.truetype(name,size)
            except OSError:pass
        raise RuntimeError('Install a supported local title font')
    display=v['text']
    if v['style']=='editorial' and display.isascii():display='\n'.join('\u2009'.join(line) for line in display.split('\n'))
    im=Image.new('RGBA',(width,height),(0,0,0,0));d=ImageDraw.Draw(im);spacing=max(2,round(size*.24))
    f=font(size);box=d.multiline_textbbox((0,0),display,font=f,spacing=spacing,align='center',stroke_width=0)
    # Safe-zone sizing is deterministic and preserves aspect; never clip long titles.
    avail_w=width*.92;avail_h=height*.84
    ratio=min(1,avail_w/max(1,box[2]-box[0]),avail_h/max(1,box[3]-box[1]))
    if ratio<1:
        size=max(8,int(size*ratio));f=font(size);spacing=max(2,round(size*.24));box=d.multiline_textbbox((0,0),display,font=f,spacing=spacing,align='center')
    bw,bh=box[2]-box[0],box[3]-box[1]
    while (bw>avail_w or bh>avail_h) and size>8:
        size-=1;f=font(size);spacing=max(2,round(size*.24));box=d.multiline_textbbox((0,0),display,font=f,spacing=spacing,align='center');bw,bh=box[2]-box[0],box[3]-box[1]
    if bw>avail_w or bh>avail_h:raise ValueError('Title too long for safe margins; shorten it or add line breaks')
    x=min(max(width*v['x']-bw/2,width*.04),width*.96-bw);y=min(max(height*v['y']-bh/2,height*.04),height*.96-bh)
    d.multiline_text((x-box[0],y-box[1]),display,font=f,fill=COLORS[v['color']],align='center',spacing=spacing)
    im.save(path);return {'bounds':[round(x),round(y),bw,bh],'size_px':size}
