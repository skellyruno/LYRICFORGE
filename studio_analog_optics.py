"""Original, seeded, bounded optical animation and whole-film cue placement."""
from pathlib import Path
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def animate(kind, seed, frames, folder):
    if kind not in ('burn','leader') or type(frames) is not int or not 12<=frames<=24:
        raise ValueError('Invalid optical animation')
    folder=Path(folder);folder.mkdir();w,h=640,360
    yy,xx=np.mgrid[0:h,0:w].astype(np.float32);rng=np.random.default_rng(seed)
    side=int(rng.choice([-1,1]));phase=float(rng.uniform(0,2*math.pi))
    scratches=[(int(rng.integers(12,w-12)),int(rng.integers(-12,12)),int(rng.integers(0,h//3)),int(rng.integers(28,74))) for _ in range(6)]
    try:font=ImageFont.truetype('DejaVuSans.ttf',112)
    except OSError:
        try:font=ImageFont.truetype('arial.ttf',112)
        except OSError:font=ImageFont.load_default()
    for i in range(frames):
        t=i/(frames-1);pulse=math.sin(math.pi*t);weave=math.sin(phase+i*.53)*2.8
        if kind=='burn':
            cx=(w*(.06+.52*t) if side==1 else w*(.94-.52*t))+weave
            radius=w*(.19+.23*pulse)
            field=np.exp(-((xx-cx)/radius)**2-((yy-h*(.4+.12*t))/(h*.72))**2)
            warm=np.clip(field*1.3,0,1);rgba=np.stack((228+27*warm,139+97*warm,75+122*warm,field*(125+85*pulse)),axis=-1)
        else:
            cx=w/2+weave;cy=h/2+math.cos(phase+i*.4)*2
            field=np.clip(1-((xx-cx)/(w*.74))**2-((yy-cy)/(h*.85))**2,0,1)
            rgba=np.stack((np.full_like(field,231),np.full_like(field,218),np.full_like(field,182),field*(155+45*pulse)),axis=-1)
        image=Image.fromarray(np.uint8(np.clip(rgba,0,255)),'RGBA');d=ImageDraw.Draw(image)
        for x,lean,y,alpha in scratches:
            offset=round(weave+math.sin(i*.12+x)*2)
            d.line((x+offset,y,x+lean+offset,h-12),fill=(38,27,21,alpha),width=1)
        # Moving dust, seeded by the event; no dependence on global RNG.
        dust=np.random.default_rng(seed*37+i)
        for _ in range(25):
            x,y=int(dust.integers(w)),int(dust.integers(h));r=int(dust.integers(1,3))
            d.ellipse((x,y,x+r,y+r),fill=(26,22,19,int(dust.integers(25,100))))
        if kind=='leader':
            cx,cy=round(cx),round(cy);r=114;box=(cx-r,cy-r,cx+r,cy+r)
            d.pieslice(box,-90,-90+360*t,fill=(58,51,43,42))
            d.ellipse(box,outline=(43,37,28,125),width=2);d.ellipse((cx-r+8,cy-r+8,cx+r-8,cy+r-8),outline=(43,37,28,70),width=1)
            d.line((cx,25,cx,h-25),fill=(45,40,32,60),width=1)
            d.line((45,cy,w-45,cy),fill=(45,40,32,60),width=1)
            d.text((cx,cy),str(max(1,3-int(t*3))),font=font,anchor='mm',fill=(30,27,23,175))
        image.save(folder/f'{i:04d}.png',compress_level=1)
    return folder/'%04d.png'


def spread(candidates, start, end):
    """Prefer temporal coverage, not just the earliest eligible scene.
    Candidate order breaks ties; preserve a leading accent if available.
    """
    rows=sorted(candidates,key=lambda row:row[0])
    if not rows:return
    at=np.asarray([r[0] for r in rows],dtype=np.int64)
    distance=np.minimum(np.abs(at-start),np.abs(at-end));i=0
    for _ in rows:
        yield rows[i]
        np.minimum(distance,np.abs(at-at[i]),out=distance)
        distance[i]=-1;i=int(np.argmax(distance))



def crop_center(windows, start, end):
    """Return a crop only when observed motion fits within half the image.
    Motion support, not identity, foreground segmentation or bounding boxes.
    """
    rows=[r for r in windows if start-15<=r[0]<end]
    if not rows:return None
    lo=min(r[1] for r in rows);hi=max(r[2] for r in rows)
    if hi-lo>.43:return None
    center=float(np.clip((lo+hi)/2,.25,.75));center=round(center*8)/8
    if lo<center-.25+.02 or hi>center+.25-.02:return None
    return center
