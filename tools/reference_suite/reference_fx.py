"""Opt-in reference-inspired 2D effects. BGR uint8, normalized coordinates.
Masks and anchors must be supplied by a trusted track or an authored timeline.
No identity, 3D, physical contact or lyric inference is implied.
"""
import math
import cv2 as cv
import numpy as np


def unit(v):
    if not math.isfinite(v) or not 0 <= v <= 1:
        raise ValueError('expected normalized finite value')
    return float(v)


def frame(f):
    if f.dtype != np.uint8 or f.ndim != 3 or f.shape[2] != 3 or min(f.shape[:2]) < 8 or max(f.shape[:2]) > 4096:
        raise ValueError('expected bounded BGR frame')
    return f


def matte(m, shape):
    a = np.asarray(m, np.float32)
    if a.shape != shape or not np.isfinite(a).all() or a.min() < 0 or a.max() > 1:
        raise ValueError('invalid matte')
    return a


def mix(a, b, opacity):
    frame(a); frame(b)
    if a.shape != b.shape:
        raise ValueError('frame mismatch')
    k = unit(opacity) if np.ndim(opacity) == 0 else matte(opacity, a.shape[:2])[..., None]
    return np.rint(a.astype(np.float32)*(1-k)+b.astype(np.float32)*k).clip(0,255).astype(np.uint8)


def grade(f, look, amount=1.):
    """Luminance-preserving split chroma; keep deep black and bright whites neutral."""
    frame(f); amount=unit(amount)
    looks={'sunset':(.84,(.015,-.010,-.035),(-.11,.025,.095)), 'emerald':(.74,(-.03,.055,-.045),(-.04,.035,-.025)), 'noir':(.70,(.045,.005,-.018),(-.035,.01,.035)), 'daylight':(.95,(.018,.005,-.012),(-.028,.004,.025)), 'monochrome':(0.,(0,0,0),(0,0,0)), 'ritual':(.68,(-.015,-.018,.025),(-.035,.004,.055))}
    if look not in looks: raise ValueError('unknown look')
    if amount==0:return f.copy()
    sat,low,high=looks[look];x=f.astype(np.float32)/255; l=x@np.float32([.114,.587,.299]); y=l[...,None]+(x-l[...,None])*sat
    for weight,color in ((4*l*(1-l)**2,low),(4*l*l*(1-l),high)):
        c=np.asarray(color,np.float32);c-=c@np.float32([.114,.587,.299]);y+=weight[...,None]*c
    return mix(f,np.rint(y.clip(0,1)*255).astype(np.uint8),amount)


def spotlight(f, center, radii, amount=.65, outside=.35):
    frame(f);x,y=map(unit,center);rx,ry=map(unit,radii);amount=unit(amount);outside=unit(outside)
    if min(rx,ry)<.025:raise ValueError('spotlight too small')
    h,w=f.shape[:2]; yy,xx=np.ogrid[:h,:w];r=((xx/w-x)/rx)**2+((yy/h-y)/ry)**2
    gain=1-amount*outside*(1-np.exp(-r*1.5));return np.rint(f*gain[...,None]).astype(np.uint8)


def negative(f, phase, amount=.72):
    """Single continuous pulse, not a repeating full-screen strobe."""
    frame(f);p=unit(phase);k=unit(amount)*math.sin(math.pi*p)**2
    return mix(f,255-f,k)


def smear(f, phase, axis='x'):
    frame(f);p=unit(phase);h,w=f.shape[:2]
    if axis not in ('x','y'):raise ValueError('invalid axis')
    if p in (0,1):return f.copy()
    k=max(1,round(math.sin(math.pi*p)*min(h,w)*.065)|1)
    return cv.blur(f,(k,1) if axis=='x' else (1,k))


def mirror(f, axis='x'):
    frame(f);out=f.copy();h,w=f.shape[:2]
    if axis=='x':out[:,w//2+(w%2):]=f[:,:w//2][:,::-1]
    elif axis=='y':out[h//2+(h%2):]=f[:h//2][::-1]
    else:raise ValueError('invalid axis')
    return out


def film(f, index, amount=.45, seed=0):
    """Deterministic grain, scan texture and chromatic edge split; no white flashes."""
    frame(f);a=unit(amount)
    if not isinstance(index,int) or index<0:raise ValueError('invalid frame clock')
    if a==0:return f.copy()
    h,w=f.shape[:2];rng=np.random.default_rng([seed,index]);g=rng.normal(0,4*a,(h,w)).astype(np.float32);y=f.astype(np.float32)+g[...,None];y[::3]*=1-.045*a
    shift=max(1,round(w*.002*a));y[:,:,0]=np.pad(y[:,:,0],((0,0),(shift,0)),mode='edge')[:,:w];y[:,:,2]=np.pad(y[:,:,2],((0,0),(0,shift)),mode='edge')[:,shift:];return np.rint(y.clip(0,255)).astype(np.uint8)


def cover(f,w,h):
    frame(f)
    if not 8<=w<=4096 or not 8<=h<=4096:raise ValueError('invalid crop')
    sh,sw=f.shape[:2];s=max(w/sw,h/sh);nw,nh=max(w,round(sw*s)),max(h,round(sh*s));r=cv.resize(f,(nw,nh));x,y=(nw-w)//2,(nh-h)//2;return r[y:y+h,x:x+w]


def portal(f, donor, rect, amount=1., foreground=None):
    """Independent moving rectangular insert, with optional actual foreground matte."""
    frame(f);frame(donor);a=unit(amount);x,y,w,h=map(unit,rect);H,W=f.shape[:2]
    if x+w>1 or y+h>1 or min(w,h)<.04:raise ValueError('invalid portal rectangle')
    l,t,r,b=round(x*W),round(y*H),round((x+w)*W),round((y+h)*H)
    if min(r-l,b-t)<8:raise ValueError('portal too small')
    out=f.copy();p=cover(donor,r-l,b-t);k=np.full((b-t,r-l),a,np.float32)
    if foreground is not None:k*=1-matte(foreground,(H,W))[t:b,l:r]
    out[t:b,l:r]=mix(f[t:b,l:r],p,k);return out


def ghost(f, donor, mask, phase, opacity=.44, offset=(-.055,.015), foreground=None):
    """Independently delayed frame and its own matte, pulsed locally, not full frame."""
    frame(f);frame(donor);p=unit(phase);o=unit(opacity)
    if f.shape!=donor.shape:raise ValueError('donor shape')
    h,w=f.shape[:2];m=matte(mask,(h,w));dx,dy=offset
    if not all(math.isfinite(v) and abs(v)<=.5 for v in offset):raise ValueError('invalid ghost offset')
    # Two distinct apparitions with a quiet interval; raised cosine edge.
    k=max(math.sin(math.pi*np.clip(p/.40,0,1))**2, .78*math.sin(math.pi*np.clip((p-.60)/.40,0,1))**2)*o
    if k<1e-7:return f.copy()
    M=np.float32([[1,0,dx*w],[0,1,dy*h]]);a=cv.warpAffine(m,M,(w,h));pre=cv.warpAffine(donor.astype(np.float32)*m[...,None],M,(w,h));rgb=np.divide(pre,a[...,None],out=np.zeros_like(pre),where=a[...,None]>1e-6)
    if foreground is not None:a*=1-matte(foreground,(h,w))
    return mix(f,np.rint(rgb.clip(0,255)).astype(np.uint8),np.clip(a*k,0,1))


def asset(f, rgba, anchor, height, opacity=1., foreground=None, shadow=0., surface=None):
    """Alpha-safe miniature/oversized artwork on authored anchor and contact surface.
    BGRA asset, bottom-center registration, explicitly supplied foreground and surface.
    """
    frame(f);x,y=map(unit,anchor);hscale=unit(height);o=unit(opacity);s=unit(shadow);h,w=f.shape[:2]
    if rgba.dtype!=np.uint8 or rgba.ndim!=3 or rgba.shape[2]!=4 or min(rgba.shape[:2])<2 or max(rgba.shape[:2])>4096:raise ValueError('invalid artwork')
    if hscale==0 or o==0:return f.copy()
    th=max(1,round(h*hscale));tw=max(1,round(th*rgba.shape[1]/rgba.shape[0]));
    if tw>w*3:raise ValueError('artwork too wide')
    a=rgba[:,:,3].astype(np.float32)/255; pre=rgba[:,:,:3].astype(np.float32)*a[...,None];a=cv.resize(a,(tw,th));pre=cv.resize(pre,(tw,th));l,t=round(x*w-tw/2),round(y*h-th);r,b=l+tw,t+th;L,T,R,B=max(0,l),max(0,t),min(w,r),min(h,b);out=f.copy()
    if R<=L or B<=T:return out
    fg=np.zeros((h,w),np.float32) if foreground is None else matte(foreground,(h,w));sl=(slice(T-t,B-t),slice(L-l,R-l));aa=a[sl];rgb=np.divide(pre[sl],aa[...,None],out=np.zeros_like(pre[sl]),where=aa[...,None]>1e-6)
    if s and surface is not None:
        yy,xx=np.ogrid[:h,:w];contact=np.exp(-(((xx-x*w)/max(2,tw*.45))**2+((yy-y*h)/max(2,th*.055))**2)*2).astype(np.float32)*matte(surface,(h,w))*(1-fg)*s;out=mix(out,np.zeros_like(out),contact)
    k=(aa*o*(1-fg[T:B,L:R]))[...,None];roi=out[T:B,L:R];out[T:B,L:R]=np.rint(roi.astype(np.float32)*(1-k)+rgb*k).clip(0,255).astype(np.uint8);return out


def cue_plan(duration, fps, cues, *, seed=42, budget=5):
    """Sparse frame-exact motif events. Cues are supplied measured onset candidates.
    Intro always present; strong cues pre-reveal, one seeded surprise; no repeat stamps.
    """
    if not math.isfinite(duration) or not 3<=duration<=480 or not 1<=fps<=120 or not 2<=budget<=8:raise ValueError('invalid timeline')
    total=round(duration*fps); intro=max(1,min(round(1.1*fps),total//6)); events=[dict(at=0,frames=intro,role='intro',placement='center')]; gap=round(min(7,duration/5)*fps)
    candidates=[]
    for t,strength in cues:
        if not math.isfinite(t) or not math.isfinite(strength) or not 0<=t<=duration or not 0<=strength<=1:continue
        if strength>=.55:candidates.append((strength,round(t*fps)))
    for strength,at in sorted(candidates,reverse=True):
        if len(events)>=budget-1:break
        start=at-round(.28*fps);n=max(1,round(.82*fps))
        if start<intro+gap or start+n>total-gap or any(abs(start-e['at'])<gap for e in events):continue
        events.append(dict(at=start,frames=n,role='accent',placement=('background','collage','center','detail')[((len(events)-1)%4)],cue_frame=at))
        if len(events)>=budget-1:break
    rng=np.random.default_rng(seed);options=[i for i in range(intro+gap,total-gap,max(1,round(.17*fps))) if all(abs(i-e['at'])>=gap for e in events)]
    if options:events.append(dict(at=int(rng.choice(options)),frames=max(1,round(.36*fps)),role='surprise',placement='detail'))
    return sorted(events,key=lambda e:e['at'])
