"""Opt-in reference-inspired shot compositor on the existing editorial layer clock.
Uses verified optional person probabilities, not identity or synthetic person masks.
No model downloads, no arbitrary expressions, no audio changes inside this layer.
"""
from collections import deque
import math, os, subprocess, tempfile
from pathlib import Path
import cv2 as cv
import numpy as np
from studio_media_probe import stamp, canonical_pts

MODES={'violet_editorial','nocturnal_ritual','liquid_chrome','liminal_echo'}
LABELS={'violet_editorial':'VIOLET EDITORIAL','nocturnal_ritual':'NOCTURNAL RITUAL','liquid_chrome':'LIQUID CHROME','liminal_echo':'LIMINAL ECHO'}
MAX_FRAMES=900

def config(layer):
    mode=layer.get('mode');strength=layer.get('strength',.75);seed=layer.get('seed',59)
    title=layer.get('heading','');subject=layer.get('subject',True)
    region=layer.get('region',[.0,.0,1.,1.])
    if mode not in MODES or type(strength) not in (int,float) or not math.isfinite(strength) or not .15<=strength<=1:raise ValueError('Invalid cinematic direction')
    if type(seed) is not int or not 0<=seed<=999999 or type(subject) is not bool:raise ValueError('Invalid direction controls')
    if not isinstance(title,str) or len(title)>48 or any(ord(c)<32 for c in title):raise ValueError('Invalid editorial heading')
    if not isinstance(region,(list,tuple)) or len(region)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) for v in region):raise ValueError('Invalid subject region')
    x,y,w,h=region
    if min(x,y)<0 or min(w,h)<.1 or x+w>1.000001 or y+h>1.000001:raise ValueError('Invalid subject region')
    return dict(mode=mode,delay_frames=8,strength=float(strength),seed=seed,heading=title,subject=subject,region=list(region))


def ease(x):
    x=float(np.clip(x,0,1));return x*x*(3-2*x)


def window(i,a,b,edge=18):
    return ease((i-a)/edge)*ease((b-i)/edge)


def detail_score(frame, alpha=None):
    """Readable detail, not overall brightness or a semantic jewelry detector."""
    g=cv.cvtColor(cv.resize(frame,(160,90)),cv.COLOR_BGR2GRAY).astype(np.float32)/255
    if alpha is not None:
        mask=cv.resize(alpha,(160,90))>.45
    else:mask=g>max(.06,float(np.percentile(g,80)))
    if mask.sum()<15:return 0.
    edge=np.abs(cv.Laplacian(g,cv.CV_32F));return round(float(np.clip(edge[mask].mean()*4+g[mask].std()*2,0,1)),4)


class Matte:
    """Fresh exposure-assisted inference every other tick, short flow transport.
    Do not propagate through cuts, competing components or long missing runs.
    The supplied region is a spatial selection, never a person's identity.
    """
    def __init__(self,model,region):
        self.model=model;self.region=region;self.gray=None;self.prev=None;self.misses=0;self.i=0
        self.fresh=0;self.warped=0;self.rejected=0;self.cuts=0;self.reused=0;self.last_area=None
        self.lut=np.rint(255*(np.arange(256)/255)**.60).astype(np.uint8)

    def update(self,frame):
        h,w=frame.shape[:2];sw=320;sh=max(32,round(h*sw/w));small=cv.resize(frame,(sw,sh),interpolation=cv.INTER_AREA)
        lifted=cv.LUT(cv.GaussianBlur(small,(3,3),.6),self.lut) if cv.cvtColor(small,cv.COLOR_BGR2GRAY).mean()<65 else small
        gray=cv.cvtColor(lifted,cv.COLOR_BGR2GRAY);prior=None;cut=False
        if self.gray is not None:
            cut=cv.absdiff(self.gray,gray).mean()>42
            if cut:self.prev=None;self.misses=0;self.last_area=None;self.cuts+=1
            elif self.prev is not None:
                flow=cv.calcOpticalFlowFarneback(gray,self.gray,None,.5,3,17,3,5,1.15,0)
                yy,xx=np.indices(gray.shape,dtype=np.float32);mx,my=xx+flow[:,:,0],yy+flow[:,:,1]
                old=cv.remap(self.gray,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
                reverse=cv.calcOpticalFlowFarneback(self.gray,gray,None,.5,3,17,3,5,1.15,0)
                agreement=np.linalg.norm(flow+cv.remap(reverse,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT),axis=2)<1.8
                valid=agreement&(cv.absdiff(gray,old)<24)&(mx>=1)&(mx<sw-1)&(my>=1)&(my<sh-1)
                prior=cv.remap(self.prev,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)*valid
                core=prior>.55
                if core.sum()<12 or core.sum()<.55*(self.prev>.55).sum():prior=None
        x,y,rw,rh=self.region;allowed=np.zeros(gray.shape,np.float32);allowed[round(y*sh):round((y+rh)*sh),round(x*sw):round((x+rw)*sw)]=1
        if self.i%2==0 or prior is None or self.misses:
            l,r=round(x*sw),round((x+rw)*sw);top,bottom=round(y*sh),round((y+rh)*sh)
            crop=lifted[top:bottom,l:r];q=np.asarray(self.model.probability(crop),np.float32);self.fresh+=1
            if q.shape!=crop.shape[:2] or not np.isfinite(q).all() or q.min()<0 or q.max()>1.00001:raise RuntimeError('Invalid performer model output')
            p=np.zeros_like(gray,dtype=np.float32);p[top:bottom,l:r]=q
            count,lab,stats,_=cv.connectedComponentsWithStats((p>.48).astype(np.uint8),8)
            ids=sorted(range(1,count),key=lambda j:int(stats[j,cv.CC_STAT_AREA]),reverse=True)
            area=float((p>.5).mean());strong=float((p>.78).mean())
            trusted=bool(ids and .003<=area<=.68 and strong>=max(.001,.12*area) and (len(ids)==1 or stats[ids[1],cv.CC_STAT_AREA]<.45*stats[ids[0],cv.CC_STAT_AREA]))
            if trusted:
                support=cv.dilate((lab==ids[0]).astype(np.uint8),np.ones((7,7),np.uint8));p*=support
                if prior is not None:
                    # Only uncertain edges borrow the prior; current strong evidence wins.
                    uncertain=(p>.20)&(p<.82);p[uncertain]=.68*p[uncertain]+.32*prior[uncertain]
                self.misses=0
            elif prior is not None and self.misses<2:
                self.misses+=1;p=prior*.94;self.reused+=1
            else:p=np.zeros_like(gray,dtype=np.float32);self.misses+=1;self.rejected+=1
        else:p=prior;self.warped+=1
        p*=allowed
        self.i+=1;self.gray=gray;self.prev=p.astype(np.float32) if (p>.5).sum()>12 else None
        q=np.clip((p-.25)/.50,0,1);q=q*q*(3-2*q);q=cv.GaussianBlur(q,(3,3),.55)
        return cv.resize(q,(w,h),interpolation=cv.INTER_LINEAR).clip(0,1)


def _mix(a,b,t):return a*(1-t)+b*t


class Direction:
    def __init__(self,cfg,w,h,n):
        self.cfg=config(cfg);self.w=w;self.h=h;self.n=n;self.center=np.array([.5,.5],np.float32);self.history=deque(maxlen=13)
        self.yy,self.xx=np.mgrid[0:h,0:w].astype(np.float32);self.x=self.xx/w;self.y=self.yy/h
        self.sx=cv.resize(self.x,(max(16,w//4),max(16,h//4)));self.sy=cv.resize(self.y,(max(16,w//4),max(16,h//4)))
        rng=np.random.default_rng(self.cfg['seed']);noise=rng.random((18,32),dtype=np.float32)
        self.cloud=cv.resize(noise,(max(16,w//4),max(16,h//4)),interpolation=cv.INTER_CUBIC);self.phase=float(rng.uniform(0,6.28))
        self.previous=None;self.mask_frames=0;self.last_luma=None;self.large_steps=0;self.detail=[]
        self.title_cache={}

    def title(self,frame,heading,sub,t,light=False):
        if not heading:return frame
        key=(heading,sub,light)
        if key not in self.title_cache:
            from PIL import Image,ImageFont,ImageDraw
            im=Image.new('RGBA',(self.w,self.h));d=ImageDraw.Draw(im)
            color=(28,22,36,255) if light else (226,221,207,255)
            try:font=ImageFont.truetype('DejaVuSans.ttf',max(16,self.h//15));small=ImageFont.truetype('DejaVuSans.ttf',max(10,self.h//42))
            except OSError:font=ImageFont.load_default();small=font
            text=heading.upper()
            while len(text)>1 and d.textlength(text,font=font)>self.w*.84:text=text[:-1]
            d.text((self.w*.065,self.h*.10),text,font=font,fill=color,anchor='lt')
            d.line((self.w*.065,self.h*.20,self.w*.30,self.h*.20),fill=color,width=max(1,self.h//300))
            d.text((self.w*.065,self.h*.23),sub,font=small,fill=color,anchor='lt')
            rgba=np.array(im);self.title_cache[key]=(rgba[:,:,:3][:,:,::-1].astype(np.float32)/255,rgba[:,:,3:4].astype(np.float32)/255)
        rgb,alpha=self.title_cache[key];return _mix(frame,rgb,alpha*t)

    def frame(self,frame,matte,i):
        h,w=self.h,self.w;mode=self.cfg['mode'];s=self.cfg['strength'];p=i/max(1,self.n-1);t=i/30
        clean=cv.GaussianBlur(frame,(3,3),.55);f=clean.astype(np.float32)/255;lum=f@np.array([.0722,.7152,.2126],np.float32)
        a=np.zeros((h,w),np.float32) if matte is None else matte;good=.003<float((a>.5).mean())<.68
        if good:
            self.mask_frames+=1;mass=float(a.sum());xy=np.array([(a*self.x).sum()/mass,(a*self.y).sum()/mass]);self.center=.87*self.center+.13*xy
        else:a=np.zeros_like(a)
        self.detail.append(detail_score(frame,a if good else None))
        alpha=a[...,None];opening=1-ease(i/36);closing=ease((i-(self.n-42))/42)
        # Long envelopes, no repetitive on/off flashes. Preserve current source tick.
        accent=max(window(i,int(self.n*.22),int(self.n*.45)),window(i,int(self.n*.58),int(self.n*.80)))
        if mode=='violet_editorial':
            lift=np.power(f,.62);gray=lift@np.array([.0722,.7152,.2126],np.float32)
            tint=np.stack((gray*1.15+.042,gray*.84+.012,gray*1.04+.025),-1)
            out=_mix(lift,tint,.74*s)
            # Subject-only color field retains texture and contours; unreliable
            # masks simply leave the graded frame, never a fabricated shape.
            violet=np.stack((.46+.40*gray,.065+.19*gray,.37+.32*gray),-1)
            out=_mix(out,violet,alpha*accent*.92*s)
            canvas=max(window(i,0,int(self.n*.20),24),window(i,int(self.n*.43),int(self.n*.62),24),closing*.72)
            if canvas>.001:
                scale=1-.33*canvas;cw=max(2,round(w*scale));ch=max(2,round(h*scale));x=max(0,min(w-cw,round((w-cw)*(.25+.30*math.sin(t*.32+self.phase)))));y=(h-ch)//2
                paper=np.full_like(out,[.91,.90,.93]);paper[y:y+ch,x:x+cw]=cv.resize(out,(cw,ch),interpolation=cv.INTER_AREA)
                # Fine violet graphic accent, not an opaque cover over the performer.
                bar=max(2,round(w*.004));paper[y:y+ch,max(0,x-bar-5):max(0,x-5)]=[.48,.25,.55]
                out=_mix(out,paper,ease(canvas*1.5))
            out=self.title(out,self.cfg['heading'],'01 / CHROMATIC STUDY',max(opening*.85,closing*.9)*(1-.55*canvas),False)
        elif mode=='nocturnal_ritual':
            cx,cy=self.center;distance=((self.x-cx)/.31)**2+((self.y-(cy+.05))/.49)**2
            spot=np.exp(-distance);rim=np.clip(cv.dilate(a,np.ones((7,7),np.uint8))-a,0,1)
            # Preserve low-light headroom, lift localized areas rather than crushing
            # shadows; no claim that this reconstructs physical incident light.
            lift=np.power(f,.68);warm=np.array([.82,1.03,1.24],np.float32)
            out=lift*(.28+.90*spot[...,None])*warm
            out+=alpha*spot[...,None]*np.array([.018,.046,.065],np.float32)*s
            out+=rim[...,None]*np.array([.018,.062,.10],np.float32)*s*.45
            # Drifting procedural haze in two depth-ordered planes. The
            # foreground matte is an occlusion proxy, not metric depth.
            cloud=cv.resize(np.roll(self.cloud,round(t*1.3),axis=1),(w,h),interpolation=cv.INTER_LINEAR)
            fog=np.clip((cloud-.27)*1.35,0,.75)*np.exp(-((self.y-.68)/.26)**2)*spot*(.36+.53*accent)*s
            behind=fog*(1-a);front=fog*.09
            out=_mix(out,np.array([.24,.34,.44],np.float32),behind[...,None]);out=_mix(out,np.array([.19,.27,.31],np.float32),front[...,None])
            emerald=np.exp(-(((self.x-(cx+.22))/.18)**2+((self.y-.47)/.38)**2))*(1-a)
            out+=emerald[...,None]*np.array([.012,.12,.022],np.float32)*accent*s
            beam=np.exp(-((self.x-cx-(self.y-.25)*.13)/(.045+.25*self.y))**2)*np.clip((.94-self.y)/.65,0,1)
            out+=beam[...,None]*(1-alpha)*np.array([.014,.030,.051],np.float32)*(.25+.55*accent)*s
            out=self.title(out,self.cfg['heading'],'02 / AFTER DARK',max(opening,closing),False)
        elif mode=='liquid_chrome':
            gray=np.power(lum,.59);cool=np.stack((gray*1.16+.015,gray*.99,gray*.91),-1);out=_mix(np.power(f,.76),cool,.77*s)
            if accent>.005:
                dx=np.sin(self.y*19+t*1.8+np.sin(self.x*8-t*.7))*w*.022*accent*s
                dy=np.cos(self.x*15-t*1.1)*h*.012*accent*s
                refract=cv.remap(out,self.xx+dx,self.yy+dy,cv.INTER_LINEAR,borderMode=cv.BORDER_REFLECT_101)
                # Distortion lives mostly in the environment, not across the face.
                out=_mix(out,refract,(1-alpha)*accent*.9)
                smooth=cv.GaussianBlur(gray,(0,0),max(1.,w/180));metal=(.5+.5*np.sin(smooth*7+self.x*10-self.y*9+t*.8))**2
                chromed=np.stack((.10+.65*metal,.09+.57*metal,.08+.52*metal),-1)
                out=_mix(out,chromed,alpha*accent*s*.85)
            out=self.title(out,self.cfg['heading'],'03 / REFRACTED SIGNAL',max(opening,closing),False)
        else:
            lift=np.power(f,.67);out=lift*np.array([1.05,1.05,.85],np.float32)*(.85+.15*(1-alpha))
            # Short bounded delayed matte histories, positioned independently and
            # occluded by the current subject. No full-frame delayed video.
            if self.previous is not None and cv.absdiff(cv.resize(frame,(96,54)),self.previous).mean()>40:self.history.clear()
            self.previous=cv.resize(frame,(96,54))
            if len(self.history)>=12 and accent>0:
                for delay,shift,color in [(12,-.16,[.23,.32,.22]),(6,.13,[.34,.44,.30])]:
                    old=self.history[-delay];m=np.array([[1,0,shift*w],[0,1,0]],np.float32);moved=cv.warpAffine(old,m,(w,h),flags=cv.INTER_LINEAR)
                    out=_mix(out,np.array(color,np.float32),moved[...,None]*(1-alpha)*accent*s*.86)
            self.history.append(a.astype(np.float16).astype(np.float32))
            out=self.title(out,self.cfg['heading'],'04 / LIMINAL ECHO',max(opening,closing),False)
        # A gentle gesture-responsive push-in follows stable matte centroid.
        # It is modest and independent of subject identity or skeletal joints.
        if mode in ('nocturnal_ritual','liminal_echo') and good:
            detail=window(i,int(self.n*.34),int(self.n*.55),24) if self.detail[-1]>.025 else 0.
            z=1+.28*s*detail+.045*s*accent;cx,cy=self.center
            m=np.array([[z,0,(.5-cx)*w*min(.32,z-1)-(z-1)*w/2],[0,z,(.5-cy)*h*min(.24,z-1)-(z-1)*h/2]],np.float32)
            out=cv.warpAffine(out,m,(w,h),flags=cv.INTER_LINEAR,borderMode=cv.BORDER_REFLECT_101)
        out*=1-.45*closing
        # Limit effect-created global exposure jumps; never claim photosensitivity certification.
        mean=float((out@np.array([.0722,.7152,.2126],np.float32)).mean())
        if self.last_luma is not None and abs(mean-self.last_luma)>.10:
            self.large_steps+=1;limit=self.last_luma+float(np.clip(mean-self.last_luma,-.10,.10));out*=max(.1,limit)/max(.1,mean);mean=limit
        self.last_luma=mean
        return np.uint8(np.clip(out*255+.5,0,255))

    def report(self):
        return dict(mode=self.cfg['mode'],frames=self.n,matte_frames=self.mask_frames,detail_score=round(float(np.mean(self.detail)),4) if self.detail else 0.,exposure_corrections=self.large_steps,scope='Local picture composite; lighting and haze are artistic 2D effects, not reconstructed scene radiometry')


def render_variants(base,at,n,outputs,w,h,*,cancel=lambda:None,model=None):
    """One canonical decode and shared mask inference across reviewed alternatives."""
    if type(at) is not int or at<0 or type(n) is not int or not 24<=n<=MAX_FRAMES or any(type(v) is not int or v%2 or not 32<=v<=1920 for v in (w,h)) or not 1<=len(outputs)<=4:raise ValueError('Invalid evolution shot budget')
    base=Path(base);version=stamp(base);configs=[config(c) for c,_ in outputs];targets=[Path(p).absolute() for _,p in outputs]
    if len(set(targets))!=len(targets) or any(p.exists() or p.is_symlink() or p==base.resolve() for p in targets):raise ValueError('Use distinct new shot outputs')
    if model is None and any(c['subject'] for c in configs) and os.environ.get('SKELLYMOTION_PERFORMER_MODELS'):
        from studio_performer import Performer
        model=Performer(mask=True)
    regions={tuple(c['region']) for c in configs if c['subject']}
    if len(regions)>1:raise ValueError('Shared variants require the same subject region')
    tracker=Matte(model,next(iter(regions))) if model is not None and regions else None
    engines=[Direction(c,w,h,n) for c in configs];procs=[];paths=[];logs=[];cap=cv.VideoCapture(str(base))
    try:
        if not cap.isOpened() or abs(cap.get(cv.CAP_PROP_FPS)-30)>.001 or not cap.set(cv.CAP_PROP_POS_FRAMES,at) or round(cap.get(cv.CAP_PROP_POS_FRAMES))!=at:raise ValueError('Evolution needs normalized 30fps footage')
        with tempfile.TemporaryDirectory(prefix='evolution-',dir=targets[0].parent) as tmp:
            for j in range(len(outputs)):
                path=Path(tmp)/f'{j}.mp4';paths.append(path);log=tempfile.TemporaryFile();logs.append(log)
                procs.append(subprocess.Popen(['ffmpeg','-v','error','-nostdin','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r','30','-i','pipe:0','-an','-c:v','libx264','-threads','2','-preset','veryfast','-crf','18','-pix_fmt','yuv420p','-video_track_timescale','30000','-movflags','+faststart',str(path)],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=log))
            for i in range(n):
                cancel();ok,f=cap.read()
                if not ok:raise ValueError('Evolution source ended early')
                if f.shape[:2]!=(h,w):f=cv.resize(f,(w,h),interpolation=cv.INTER_AREA)
                matte=tracker.update(f) if tracker else None
                for c,e,p in zip(configs,engines,procs):p.stdin.write(e.frame(f,matte if c['subject'] else None,i).tobytes())
            for p in procs:p.stdin.close()
            for p in procs:
                if p.wait(timeout=120):raise RuntimeError('Evolution picture encode failed')
            from studio_sequence_quality import probe
            for path in paths:
                s=probe(path,'-show_streams')['streams'][0];packets=probe(path,'-select_streams','v:0','-show_packets','-show_entries','packet=pts')['packets']
                if (s['width'],s['height'])!=(w,h) or not canonical_pts(packets,s['time_base'],n):raise RuntimeError('Evolution picture clock mismatch')
            cancel()
            if stamp(base)!=version:raise ValueError('Evolution source changed')
            from studio_atomic_publish import publish_staged
            for path,target in zip(paths,targets):publish_staged(path,target)
    finally:
        cap.release()
        for p in procs:
            if p.poll() is None:p.kill();p.wait()
            if p.stdin and not p.stdin.closed:p.stdin.close()
        for log in logs:log.close()
    evidence={'model':'verified person probability' if tracker else 'not configured; subject effects bypassed','fresh':tracker.fresh if tracker else 0,'warped':tracker.warped if tracker else 0,'rejected':tracker.rejected if tracker else 0,'short_recovery':tracker.reused if tracker else 0,'cuts':tracker.cuts if tracker else 0}
    return [dict(e.report(),subject_evidence=evidence) for e in engines]


def render(base,layer,output,width,height,*,cancel=lambda:None,model=None):
    return render_variants(base,layer['at'],layer['length'],[(layer,output)],width,height,cancel=cancel,model=model)[0]
