"""Bounded source-clock picture finishing, shared by saved layers and FFmpeg.
Only numeric keyframes enter the graph. No user expressions, files or filter names.
"""
import math

MAX_KEYS=16
MAX_EFFECT_FRAMES=1800


def validate(keys,source_frames):
    if not isinstance(keys,list) or not 2<=len(keys)<=MAX_KEYS:
        raise ValueError('Picture effects require 2–16 ordered source-frame keys')
    out=[];last=-1
    for k in keys:
        if not isinstance(k,dict) or set(k)!={'frame','glow','chromatic'}:
            raise ValueError('Invalid picture effect key')
        f=k['frame'];g=k['glow'];c=k['chromatic']
        if type(f) is not int or not last<f<source_frames:
            raise ValueError('Picture effect keys must be inside source media')
        if any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=limit for v,limit in ((g,.35),(c,.12))):
            raise ValueError('Invalid picture effect intensity')
        out.append(dict(frame=f,glow=float(g),chromatic=float(c)));last=f
    return out


def sample(keys,frame):
    if frame<=keys[0]['frame']:return keys[0]['glow'],keys[0]['chromatic']
    for a,b in zip(keys,keys[1:]):
        if frame<b['frame']:
            p=(frame-a['frame'])/(b['frame']-a['frame']);p=p*p*(3-2*p)
            return tuple(a[k]+(b[k]-a[k])*p for k in ('glow','chromatic'))
    return keys[-1]['glow'],keys[-1]['chromatic']


def graph(keys,offset,frames,width,height,prefix,source_frames):
    """Return a local-clock graph fragment and its input/output labels, or None.
    RGB bright-pass blur + screen blend; opposing channel displacement is
    quantized to bounded pixel shifts. Both filters use fixed names
    derived solely from a trusted renderer index and quantized runtime commands.
    """
    if type(offset) is not int or offset<0 or type(frames) is not int or not 1<=frames<=MAX_EFFECT_FRAMES:
        raise ValueError('Invalid picture effect render range')
    if type(prefix) is not int or not 0<=prefix<100:raise ValueError('Invalid effect index')
    keys=validate(keys,source_frames)
    if offset+frames>source_frames:raise ValueError('Picture effects exceed source media')
    values=[sample(keys,offset+i) for i in range(frames)]
    enabled=[any(v[j]>0 for v in values) for j in range(2)]
    if not any(enabled):return None
    p=f'fx{prefix}';names=[f'blend@{p}g',f'rgbashift@{p}c'];commands=[];prev=[None,None]
    max_shift=max(1,min(16,round(width*.009)))
    for i,(g,c) in enumerate(values):
        amounts=(round(g,3),round(c/.12*max_shift))
        updates=[]
        for j,value in enumerate(amounts):
            if enabled[j] and value!=prev[j]:
                if j==0:updates.append(f'{names[j]} all_opacity {value:.3f}')
                else:updates.extend((f'{names[j]} rh {value}',f'{names[j]} bh {-value}'))
                prev[j]=value
        if updates:commands.append(f'{max(0,i/30-0.000001):.9f} '+','.join(updates))
    # Fixed command names and numeric values only. Canonical 30fps local timestamps.
    parts=[f"[{p}in]settb=1/30,setpts=N,format=gbrp,sendcmd=c='"+';'.join(commands)+f"'[{p}start]"]
    current=f'{p}start'
    if enabled[0]:
        sigma=max(1.,min(24.,height/45))
        parts.extend([f'[{current}]split[{p}a][{p}b]',
            f"[{p}b]lutrgb=r='max(val-140,0)*2':g='max(val-140,0)*2':b='max(val-140,0)*2',gblur=sigma={sigma:.3f}[{p}blur]",
            f'[{p}a][{p}blur]{names[0]}=all_mode=screen:all_opacity=0[{p}lit]'])
        current=f'{p}lit'
    if enabled[1]:
        parts.append(f'[{current}]{names[1]}=rh=0:bh=0:edge=smear[{p}color]')
        current=f'{p}color'
    parts.append(f'[{current}]format=yuva420p[{p}out]')
    return f'{p}in',parts,f'{p}out'
