"""Opt-in After Dark R04 refinement; preserves source clock and R02 outside revised windows."""
import argparse, collections, json, math, subprocess as sp
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
W,H,FPS=960,540,24
# Keyframed foreground outlines authored from the actual 22-second shot at 480x270.
# Separate contours avoid filling open background between arm and torso.
KEYS=[
 (21.75,[(172,0),(299,0),(314,87),(329,139),(318,238),(326,270),(189,270),(191,147),(184,82)],[(138,43),(158,4),(187,4),(215,41),(216,76),(188,94),(163,79),(147,66)]),
 (22.0,[(184,0),(304,0),(321,91),(327,152),(319,241),(331,270),(199,270),(194,141),(191,79)],[(138,34),(161,0),(188,4),(213,36),(217,79),(192,107),(165,91),(144,67)]),
 (22.25,[(192,0),(309,0),(330,95),(342,149),(331,240),(343,270),(209,270),(202,155),(201,84)],[(142,27),(160,5),(186,13),(213,51),(218,100),(192,129),(170,107),(150,65)]),
 (22.5,[(194,0),(308,0),(328,94),(344,152),(338,243),(344,270),(214,270),(202,163),(204,87)],[(118,102),(136,70),(160,64),(209,97),(221,124),(196,159),(156,162),(124,146)]),
 (22.75,[(190,0),(309,0),(325,93),(344,156),(335,246),(343,270),(208,270),(199,160),(201,89)],[(113,100),(134,67),(157,65),(209,98),(218,126),(191,158),(152,157),(122,144)]),
 (23.0,[(185,0),(309,0),(326,88),(342,147),(335,241),(342,270),(204,270),(195,149),(197,82)],[(132,55),(151,19),(177,18),(211,72),(219,113),(189,135),(164,112),(140,86)]),
 (23.25,[(182,0),(304,0),(324,82),(341,150),(329,244),(339,270),(202,270),(193,145),(195,79)],[(119,48),(135,26),(171,25),(212,52),(221,91),(189,107),(155,89),(128,71)])]
GHOSTS=[(5.8,6.65,.32,-92),(18.45,19.25,.38,110),(26.85,27.65,.26,-130),(35.45,36.22,.32,118),(52.55,53.45,.38,-160)]
COLLAGES=[(9.1,10.15,'portrait'),(30.45,31.55,'contact'),(42.0,43.15,'triptych')]
def fade(t,a,b,edge=.16):
 return max(0.,min(1.,(t-a)/edge,(b-t)/edge))
def foreground(t):
 times=[k[0] for k in KEYS];j=int(np.clip(np.searchsorted(times,t)-1,0,len(times)-2));a,b=KEYS[j:j+2];u=float(np.clip((t-a[0])/(b[0]-a[0]),0,1));m=np.zeros((270,480),np.uint8)
 for x,y in zip(a[1:],b[1:]):
  pts=np.rint(np.array(x)*(1-u)+np.array(y)*u).astype(np.int32);cv2.fillPoly(m,[pts],255)
 return cv2.resize(cv2.GaussianBlur(m,(5,5),.9),(W,H),interpolation=cv2.INTER_LINEAR)
def grade(f):
 ycc=cv2.cvtColor(f,cv2.COLOR_BGR2YCrCb);y=ycc[:,:,0]; lut=np.uint8(np.clip((np.arange(256)/255.)**.40*255,0,255)); ycc[:,:,0]=cv2.LUT(y,lut);c=ycc[:,:,1:].astype(np.float32)-128;fac=np.clip(y.astype(np.float32)/38,.1,1)*.52;ycc[:,:,1:]=np.clip(128+c*fac[:,:,None],0,255).astype(np.uint8);g=cv2.cvtColor(ycc,cv2.COLOR_YCrCb2BGR);g[:,:,1]=cv2.add(g[:,:,1],2);return cv2.convertScaleAbs(g,alpha=.98,beta=0)
def asset_alpha(path):
 im=cv2.imread(str(path),cv2.IMREAD_UNCHANGED)
 if im is None or im.ndim!=3 or im.shape[2]!=4:raise ValueError('transparent emblem PNG required')
 return im[:,:,3]
def emblem(f,alpha,center,size,ink,opacity=1.,mask=None):
 # Resample alpha separately to avoid dark/green fringes; never hull-fill the logo.
 a=cv2.resize(alpha,(size,size),interpolation=cv2.INTER_CUBIC).astype(np.float32)/255.;a=np.clip((a-.08)/.84,0,1);x=int(center[0]-size/2);y=int(center[1]-size/2);x0,y0=max(0,x),max(0,y);x1,y1=min(W,x+size),min(H,y+size)
 if x1<=x0 or y1<=y0:return f
 a=a[y0-y:y1-y,x0-x:x1-x]*opacity
 if mask is not None:a*=1-mask[y0:y1,x0:x1].astype(np.float32)/255
 r=f[y0:y1,x0:x1];r[:]=np.clip(r*(1-a[:,:,None])+np.array(ink,dtype=np.float32)*a[:,:,None],0,255).astype(np.uint8);return f
def blend(a,b,v):return cv2.addWeighted(a,1-v,b,v,0)
def caption_asset():
 im=Image.new('RGBA',(440,86));d=ImageDraw.Draw(im)
 def font(name,n):
  try:return ImageFont.truetype(name,n)
  except OSError:return ImageFont.load_default(size=n)
 small=font('DejaVuSansMono.ttf',12);large=font('DejaVuSans.ttf',35)
 d.text((2,0),'S K E L L Y  /  M O T I O N',font=small,fill=(215,224,215,255));d.text((0,19),'AFTER DARK',font=large,fill=(235,238,232,255));d.line((1,70,234,70),fill=(135,190,143,230),width=1)
 return cv2.cvtColor(np.array(im),cv2.COLOR_RGBA2BGRA)
def paste(f,a,x,y,op):
 h,w=a.shape[:2];r=f[y:y+h,x:x+w];m=a[:,:,3:4].astype(np.float32)*(op/255);r[:]=np.uint8(r*(1-m)+a[:,:,:3]*m)
def cover(image,w,h):
 ih,iw=image.shape[:2];scale=max(w/iw,h/ih);nw,nh=max(w,round(iw*scale)),max(h,round(ih*scale));z=cv2.resize(image,(nw,nh),interpolation=cv2.INTER_LINEAR);x,y=(nw-w)//2,(nh-h)//2;return z[y:y+h,x:x+w]
def panel(c,img,rect,mono=False):
 x,y,w,h=rect;z=cover(img,w,h)
 if mono:z=cv2.cvtColor(cv2.cvtColor(z,cv2.COLOR_BGR2GRAY),cv2.COLOR_GRAY2BGR)
 # Narrow warm-white photographic border, subtle shadow; aspect-ratio preserving.
 cv2.rectangle(c,(x-5,y-5),(x+w+8,y+h+8),(9,13,11),-1);cv2.rectangle(c,(x-2,y-2),(x+w+1,y+h+1),(160,166,152),-1);c[y:y+h,x:x+w]=z

def collage(frame,old,style,t,alpha,ink):
 # Distinct full-bleed editorial compositions with one clear primary image.
 c=cv2.convertScaleAbs(frame,alpha=.42);s=math.sin(t*1.7)
 if style=='portrait':
  panel(c,frame,(52,62,640,360));panel(c,old[:,280:670],(674+round(4*s),112,226,322),True)
  cv2.line(c,(52,447),(630,447),(114,128,115),1)
 elif style=='triptych':
  panel(c,frame,(82,58,704,396));panel(c,old[25:440,245:695],(660,265,240,210),True)
  cv2.line(c,(82,477),(603,477),(114,128,115),1)
 else:
  panel(c,frame,(90,92,704,396));panel(c,old[35:460,255:715],(688,40,192,200),True)
  emblem(c,alpha,(838,356),86,ink,.92)
 return c

def background_placement(alpha,center=(225,235),size=430):
 # Fixed composition across the event, chosen from a small safe offset grid.
 # The score uses authored foreground masks, not ground-truth segmentation.
 masks=[foreground(t).astype(np.float32)/255 for t in np.linspace(21.9,23.1,30)]
 candidates=[]
 for x in (175,190,205,225):
  for edge in (390,410,430):
   f=np.zeros((H,W,3),np.uint8);emblem(f,alpha,(x,center[1]),edge,(255,255,255));a=f[:,:,0].astype(np.float32)/255;total=a.sum()
   if total<=0:continue
   scores=[float((a*(1-m)).sum()/total) for m in masks];candidates.append((min(scores),float(np.mean(scores)),x,edge))
 # Prefer near-original size if visibility remains within two percentage points of best.
 best=max(v[0] for v in candidates);v=max((v for v in candidates if v[0]>=best-.02),key=lambda v:(v[3],v[1]));return (v[2],center[1]),v[3],v[0],v[1]
def read(stream,n):
 b=bytearray(n);v=memoryview(b);i=0
 while i<n:
  k=stream.readinto(v[i:]);
  if not k:raise EOFError(f'frame incomplete {i}/{n}')
  i+=k
 return np.frombuffer(b,np.uint8).reshape(H,W,3)
def decoder(path):return sp.Popen(['ffmpeg','-nostdin','-v','error','-threads','3','-i',str(path),'-an','-vf',f'fps={FPS},scale={W}:{H}:flags=lanczos,format=bgr24','-filter_threads','1','-frames:v','1428','-f','rawvideo','pipe:1'],stdout=sp.PIPE,bufsize=0)
def render(source,baseline,logo,out,color='white'):
 cv2.setNumThreads(1);alpha=asset_alpha(logo);placement,edge,minimum,mean=background_placement(alpha);ink=(112,191,110);intro=(235,238,232) if color=='white' else ink;title=caption_asset();d=decoder(source);p=decoder(baseline);tmp=out.with_suffix('.silent.mp4');enc=sp.Popen(['ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{W}x{H}','-r',str(FPS),'-i','pipe:0','-an','-c:v','libx264','-threads','4','-preset','veryfast','-crf','19','-pix_fmt','yuv420p',str(tmp)],stdin=sp.PIPE,bufsize=0);trail=collections.deque(maxlen=17);stats={'frames':0,'ghost_active_frames':0,'background_frames':0,'collage_frames':0,'matte_visibility_min':minimum,'matte_visibility_mean':mean,'emblem_center':placement,'emblem_size':edge}
 try:
  for i in range(1428):
   raw=read(d.stdout,W*H*3);base=read(p.stdout,W*H*3);t=i/FPS;g=grade(raw);trail.append(g);old=trail[0];f=base.copy()
   # Replace previously dense ghosts and all four earlier collage intervals, not the whole approved edit.
   for a,b in [(5.35,7.25),(8.65,10.75),(12.35,13.55),(18.15,20.0),(26.3,28.1),(30.0,32.1),(34.9,37.0),(41.55,43.8),(45.0,46.65),(52.0,54.0),(55.65,57.3)]:
    q=fade(t,a,b,.18)
    if q:f=blend(f,g,q)
   for a,b,op,dx in GHOSTS:
    q=fade(t,a,b,.12)
    if q:
     # Intermittent apparition, never a full-frame high-contrast flash.
     local=t-a;blink=1. if (local<.18 or .30<local<.47 or local>.59) else .08
     # Retain the approved R02 doubles at reduced opacity in the five selected intervals.
     f=blend(f,base,.56*q*blink)
     ghost=cv2.warpAffine(old,np.float32([[1,0,dx],[0,1,-8]]),(W,H),borderMode=cv2.BORDER_REFLECT_101);delta=cv2.absdiff(g,ghost);m=cv2.GaussianBlur(cv2.cvtColor(delta,cv2.COLOR_BGR2GRAY),(13,13),0);m=np.clip((m.astype(np.float32)-18)/48,0,1)*op*.60*q*blink;f=np.uint8(f*(1-m[:,:,None])+ghost*m[:,:,None]);stats['ghost_active_frames']+=int(blink>.5)
   for a,b,style in COLLAGES:
    q=fade(t,a,b,.17)
    if q:f=blend(f,collage(g,old,style,t,alpha,ink),q);stats['collage_frames']+=1
   if t<3.1:
    q=fade(t,-.2,3.1,.4);f=blend(base,g,q);f=cv2.convertScaleAbs(f,alpha=1-.09*q);emblem(f,alpha,(480,200),170,intro,.94*q);paste(f,title,42,420,q)
   # Rebuild the original oversized background reveal with a shot-specific, non-convex matte.
   clear=fade(t,21.5,23.55,.2)
   if clear:f=blend(base,g,clear)
   q=fade(t,21.75,23.25,.20)
   if q:
    emblem(f,alpha,placement,edge,ink,.94*q,foreground(t));stats['background_frames']+=1
   enc.stdin.write(f.tobytes());stats['frames']+=1
   if i%240==0:print(i,flush=True)
 finally:
  for x in (d,p):x.stdout.close();x.wait()
  enc.stdin.close();ret=enc.wait()
 if ret:raise RuntimeError('encode failed')
 sp.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(tmp),'-i',str(source),'-map','0:v:0','-map','1:a:0','-c','copy','-t','59.5','-movflags','+faststart',str(out)],check=True);tmp.unlink();out.with_suffix('.json').write_text(json.dumps(stats,indent=2));return stats
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('baseline',type=Path);p.add_argument('logo',type=Path);p.add_argument('out',type=Path);p.add_argument('--intro-color',choices=['white','green'],default='white');a=p.parse_args();print(render(a.source,a.baseline,a.logo,a.out,a.intro_color))
