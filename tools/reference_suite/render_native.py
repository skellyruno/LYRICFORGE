"""Native-source R05 candidate. Explicit shot-specific cue clock; R04 is untouched."""
import argparse,collections,json,subprocess as sp,hashlib
from pathlib import Path
import cv2 as cv
import numpy as np
from PIL import Image,ImageDraw,ImageFont
W,H,FPS,N=1920,1080,24,1428
GHOSTS=[(5.8,6.65,.30,-.096),(18.45,19.25,.34,.114),(26.85,27.65,.25,-.135),(35.45,36.22,.30,.123),(52.55,53.45,.34,-.167)]
COLLAGES=[(9.1,10.15,'portrait'),(30.45,31.55,'contact'),(42,43.15,'triptych')]
KEYS=[(21.75,[(172,0),(299,0),(314,87),(329,139),(318,238),(326,270),(189,270),(191,147),(184,82)],[(138,43),(158,4),(187,4),(215,41),(216,76),(188,94),(163,79),(147,66)]),(22.,[(184,0),(304,0),(321,91),(327,152),(319,241),(331,270),(199,270),(194,141),(191,79)],[(138,34),(161,0),(188,4),(213,36),(217,79),(192,107),(165,91),(144,67)]),(22.25,[(192,0),(309,0),(330,95),(342,149),(331,240),(343,270),(209,270),(202,155),(201,84)],[(142,27),(160,5),(186,13),(213,51),(218,100),(192,129),(170,107),(150,65)]),(22.5,[(194,0),(308,0),(328,94),(344,152),(338,243),(344,270),(214,270),(202,163),(204,87)],[(118,102),(136,70),(160,64),(209,97),(221,124),(196,159),(156,162),(124,146)]),(22.75,[(190,0),(309,0),(325,93),(344,156),(335,246),(343,270),(208,270),(199,160),(201,89)],[(113,100),(134,67),(157,65),(209,98),(218,126),(191,158),(152,157),(122,144)]),(23.,[(185,0),(309,0),(326,88),(342,147),(335,241),(342,270),(204,270),(195,149),(197,82)],[(132,55),(151,19),(177,18),(211,72),(219,113),(189,135),(164,112),(140,86)]),(23.25,[(182,0),(304,0),(324,82),(341,150),(329,244),(339,270),(202,270),(193,145),(195,79)],[(119,48),(135,26),(171,25),(212,52),(221,91),(189,107),(155,89),(128,71)])]
def envelope(t,a,b,edge=.15):
 q=max(0.,min(1.,(t-a)/edge,(b-t)/edge));return q*q*(3-2*q)
def matte_at(t):
 j=int(np.clip(np.searchsorted([x[0] for x in KEYS],t)-1,0,len(KEYS)-2));a,b=KEYS[j:j+2];q=np.clip((t-a[0])/(b[0]-a[0]),0,1);m=np.zeros((H,W),np.uint8)
 for x,y in zip(a[1:],b[1:]):cv.fillPoly(m,[np.rint((np.array(x)*(1-q)+np.array(y)*q)*4).astype(np.int32)],255)
 return cv.GaussianBlur(m,(13,13),2.6)
LUT=np.uint8(np.rint(255*(np.arange(256)/255)**.43).clip(0,255));CHROMA=np.uint8(np.rint(128+(np.arange(256)-128)*.52).clip(0,255))
def grade(f):
 ycc=cv.cvtColor(f,cv.COLOR_BGR2YCrCb);ycc[:,:,0]=cv.LUT(ycc[:,:,0],LUT);ycc[:,:,1]=cv.LUT(ycc[:,:,1],CHROMA);ycc[:,:,2]=cv.LUT(ycc[:,:,2],CHROMA);out=cv.cvtColor(ycc,cv.COLOR_YCrCb2BGR);out[:,:,1]=cv.add(out[:,:,1],2);return out
def logo_alpha(path):
 im=cv.imread(str(path),cv.IMREAD_UNCHANGED)
 if im is None or im.ndim!=3 or im.shape[2]!=4:raise ValueError('transparent logo required')
 a=im[:,:,3];return cv.GaussianBlur(cv.resize(a,(a.shape[1]*4,a.shape[0]*4),interpolation=cv.INTER_CUBIC),(5,5),.75)
def mark(f,a,center,size,ink,opacity=1.,fg=None):
 if opacity<=0:return
 alpha=cv.resize(a,(size,size),interpolation=cv.INTER_AREA if size<a.shape[0] else cv.INTER_CUBIC).astype(np.float32)/255
 x,y=round(center[0]-size/2),round(center[1]-size/2);l,t,r,b=max(0,x),max(0,y),min(W,x+size),min(H,y+size)
 if r<=l or b<=t:return
 k=alpha[t-y:b-y,l-x:r-x]*opacity
 if fg is not None:k*=1-fg[t:b,l:r].astype(np.float32)/255
 roi=f[t:b,l:r];roi[:]=np.rint(roi*(1-k[...,None])+np.float32(ink)*k[...,None]).clip(0,255).astype(np.uint8)
def title_asset():
 im=Image.new('RGBA',(880,172));d=ImageDraw.Draw(im);small=ImageFont.truetype('DejaVuSansMono.ttf',24);large=ImageFont.truetype('DejaVuSans.ttf',70);d.text((4,0),'S K E L L Y  /  M O T I O N',font=small,fill=(215,224,215,255));d.text((0,38),'AFTER DARK',font=large,fill=(235,238,232,255));d.line((2,140,468,140),fill=(135,190,143,230),width=2);return cv.cvtColor(np.array(im),cv.COLOR_RGBA2BGRA)
def paste(f,a,x,y,q):
 h,w=a.shape[:2];roi=f[y:y+h,x:x+w];k=a[:,:,3:4].astype(np.float32)*(q/255);roi[:]=np.rint(roi*(1-k)+a[:,:,:3]*k).astype(np.uint8)
def cover(f,w,h):
 ih,iw=f.shape[:2];s=max(w/iw,h/ih);nw,nh=max(w,round(iw*s)),max(h,round(ih*s));z=cv.resize(f,(nw,nh),interpolation=cv.INTER_AREA if s<1 else cv.INTER_CUBIC);x,y=(nw-w)//2,(nh-h)//2;return z[y:y+h,x:x+w]
def panel(out,source,rect,mono=False):
 x,y,w,h=rect;z=cover(source,w,h)
 if mono:z=cv.cvtColor(cv.cvtColor(z,cv.COLOR_BGR2GRAY),cv.COLOR_GRAY2BGR)
 cv.rectangle(out,(x-8,y-8),(x+w+14,y+h+14),(8,13,10),-1);cv.rectangle(out,(x-2,y-2),(x+w+1,y+h+1),(159,166,153),-1);out[y:y+h,x:x+w]=z
def collage(f,old,style,alpha):
 out=cv.convertScaleAbs(f,alpha=.28)
 if style=='portrait':panel(out,f,(104,122,1280,720));panel(out,old[:,560:1340],(1340,225,452,644),True);cv.line(out,(104,894),(1260,894),(125,142,128),2)
 elif style=='contact':panel(out,f,(180,184,1408,792));panel(out,old[70:920,510:1430],(1376,80,384,400),True);mark(out,alpha,(1668,712),172,(112,191,110),.92)
 else:panel(out,f,(164,116,1408,792));panel(out,old[50:880,490:1390],(1320,530,480,420),True);cv.line(out,(164,954),(1206,954),(125,142,128),2)
 return out
# Source-clock outlines for the late delayed apparition (reviewed from six source anchors).
LATE=[(51.88,[(248,96),(270,94),(290,112),(331,122),(344,141),(342,157),(323,183),(322,213),(331,250),(309,257),(274,252),(255,243),(251,214),(262,191),(262,165),(245,145)]),(52.28,[(251,94),(272,94),(291,108),(320,126),(334,145),(330,164),(314,185),(319,217),(330,249),(309,257),(275,253),(253,244),(251,213),(261,193),(263,166),(249,144)]),(52.68,[(256,90),(278,90),(293,109),(310,125),(323,145),(325,165),(312,185),(318,219),(328,249),(308,258),(274,253),(255,245),(254,216),(263,195),(264,164),(253,143)]),(52.88,[(258,89),(280,88),(295,109),(310,125),(322,145),(324,165),(312,185),(317,220),(328,249),(307,258),(274,253),(255,245),(254,216),(265,195),(264,163),(254,142)])]
def late_matte(t):
 j=int(np.clip(np.searchsorted([k[0] for k in LATE],t)-1,0,len(LATE)-2));a,b=LATE[j:j+2];q=np.clip((t-a[0])/(b[0]-a[0]),0,1);m=np.zeros((270,480),np.uint8);cv.fillPoly(m,[np.rint(np.array(a[1])*(1-q)+np.array(b[1])*q).astype(np.int32)],255);return cv.resize(cv.GaussianBlur(m,(9,9),2.2),(W,H)).astype(np.float32)/255

def ghost(f,old,t,a,b,opacity,dx):
 q=envelope(t,a,b,.12);local=t-a;blink=1. if (local<.18 or .30<local<.47 or local>.59) else .08
 if not q:return f
 if a>52:
  m=late_matte(t-16/FPS);M=np.float32([[1,0,dx*W],[0,1,-16]]);m=cv.warpAffine(m,M,(W,H));g=cv.warpAffine(old,M,(W,H),borderMode=cv.BORDER_REFLECT_101);k=m[...,None]*(q*blink*.62);return np.rint(f*(1-k)+g*k).astype(np.uint8)
 small=cv.resize(f,(480,270),interpolation=cv.INTER_AREA);donor=cv.resize(old,(480,270),interpolation=cv.INTER_AREA);diff=cv.GaussianBlur(cv.cvtColor(cv.absdiff(small,donor),cv.COLOR_BGR2GRAY),(9,9),0).astype(np.float32);m=np.clip((diff-3)/21,0,1);x=np.arange(480)[None,:];m*=np.clip((x-75)/45,0,1)*np.clip((410-x)/45,0,1);m=cv.resize(m,(W,H));M=np.float32([[1,0,dx*W],[0,1,-16]]);m=cv.warpAffine(m,M,(W,H));g=cv.warpAffine(old,M,(W,H),borderMode=cv.BORDER_REFLECT_101);k=m[...,None]*(q*blink*opacity*1.22);return np.rint(f*(1-k)+g*k).astype(np.uint8)
def frame_edit(f,old,t,alpha,title,intro):
 ink=(112,191,110)
 for a,b,z in [(3.2,4.9,1.11),(11.,12.1,1.07),(16.2,17.5,1.06),(24.,25.1,1.08),(32.6,34.,1.08),(46.8,48.2,1.07)]:
  q=envelope(t,a,b,.20)
  if q:f=cv.warpAffine(f,cv.getRotationMatrix2D((W/2,H/2),0,1+(z-1)*q),(W,H),flags=cv.INTER_CUBIC)
 # Preserve strong R04-style cool and emerald accents around sparse events.
 for a,b,c in [(3.15,4.95,(1.09,1.07,.91)),(13.90,15.45,(1.08,1.11,.90)),(49.6,51.3,(.94,1.15,.91))]:
  q=envelope(t,a,b,.25)
  if q:
   f=cv.multiply(f,tuple(float(1+(v-1)*q) for v in c)+(1.,))
 q=envelope(t,37.4,38.8,.25)
 if q:
  yy,xx=np.ogrid[:H,:W];gain=1-.22*q*(1-np.exp(-((xx/W-.49)**2/.20+(yy/H-.43)**2/.32)*3));f=np.rint(f*gain[...,None]).astype(np.uint8)
 for a,b,o,dx in GHOSTS:
  if a<t<b:f=ghost(f,old,t,a,b,o,dx)
 for a,b,s in COLLAGES:
  q=envelope(t,a,b,.18)
  if q:f=cv.addWeighted(f,1-q,collage(f,old,s,alpha),q,0)
 if t<3.1:
  q=envelope(t,-.2,3.1,.4);f=cv.convertScaleAbs(f,alpha=1-.09*q);mark(f,alpha,(960,400),340,intro,.94*q);paste(f,title,84,840,q)
 q=envelope(t,14.12,15.22,.17)
 if q:mark(f,alpha,(960,540),690,intro,.96*q)
 q=envelope(t,21.75,23.25,.20)
 if q:mark(f,alpha,(350,470),860,ink,.94*q,matte_at(t))
 q=envelope(t,39.20,39.60,.08)
 if q:mark(f,alpha,(1560,254),260,intro,.86*q)
 q=envelope(t,49.86,51.03,.20)
 if q:mark(f,alpha,(960,450),760,ink,.90*q)
 return f
def read(stream,n):
 b=bytearray(n);v=memoryview(b);i=0
 while i<n:
  k=stream.readinto(v[i:]);
  if not k:raise EOFError('truncated source frame')
  i+=k
 return np.frombuffer(b,np.uint8).reshape(H,W,3)
def render(source,logo,output,color):
 cv.setNumThreads(1);output=Path(output);temp=output.with_suffix('.silent.mp4')
 if output.exists() or temp.exists():raise FileExistsError(output)
 a=logo_alpha(logo);title=title_asset();ink=(235,238,232) if color=='white' else (112,191,110)
 d=sp.Popen(['ffmpeg','-nostdin','-v','error','-threads','2','-i',str(source),'-an','-vf','fps=24,hqdn3d=1.4:4.0:2.0:5.0,format=bgr24','-filter_threads','1','-frames:v',str(N),'-f','rawvideo','pipe:1'],stdout=sp.PIPE,bufsize=0)
 enc=sp.Popen(['ffmpeg','-nostdin','-v','error','-f','rawvideo','-pix_fmt','bgr24','-s','1920x1080','-r','24','-i','pipe:0','-an','-c:v','libx264','-threads','3','-preset','veryfast','-crf','18','-pix_fmt','yuv420p',str(temp)],stdin=sp.PIPE,bufsize=0);trail=collections.deque(maxlen=17)
 try:
  for i in range(N):
   f=grade(read(d.stdout,W*H*3));trail.append(f.copy());result=frame_edit(f,trail[0],i/FPS,a,title,ink);enc.stdin.write(result.tobytes())
   if i%240==0:print(i,flush=True)
  enc.stdin.close()
  if enc.wait():raise RuntimeError('encode failed')
  d.stdout.close()
  if d.wait():raise RuntimeError('decode failed')
  sp.run(['ffmpeg','-nostdin','-v','error','-i',str(temp),'-i',str(source),'-map','0:v:0','-map','1:a:0','-c','copy','-t','59.5','-movflags','+faststart',str(output)],check=True)
 finally:
  for p in (enc,d):
   if p.poll() is None:p.kill();p.wait()
  temp.unlink(missing_ok=True)
 print(json.dumps({'frames':N,'native_source_resolution':[W,H],'fps':FPS,'sha256':hashlib.file_digest(output.open('rb'),'sha256').hexdigest()}),flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('logo');p.add_argument('output');p.add_argument('--intro-color',choices=['white','green'],default='white');a=p.parse_args();render(a.source,a.logo,a.output,a.intro_color)
