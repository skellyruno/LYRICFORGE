"""Reviewed source-specific After Dark R08 effects; no inferred pose or depth."""
import cv2 as cv
import numpy as np
import render_native as n
import r07_effects as prior


def edge_matte(frame, mask):
    """Image-guided boundary adjustment; preserve exact foreground/background cores."""
    m=np.asarray(mask,dtype=np.float32)
    if m.shape!=frame.shape[:2] or not np.isfinite(m).all() or m.min()<0 or m.max()>1:
        raise ValueError('invalid normalized matte')
    guide=cv.resize(cv.cvtColor(frame,cv.COLOR_BGR2GRAY),(480,270),interpolation=cv.INTER_AREA).astype(np.float32)/255
    p=cv.resize(m,(480,270),interpolation=cv.INTER_AREA)
    def avg(x):return cv.boxFilter(x,-1,(9,9),normalize=True,borderType=cv.BORDER_REFLECT_101)
    mu,mp=avg(guide),avg(p)
    slope=(avg(guide*p)-mu*mp)/(np.maximum(0,avg(guide*guide)-mu*mu)+.0025)
    q=avg(slope)*guide+avg(mp-slope*mu)
    delta=cv.resize(q-p,(frame.shape[1],frame.shape[0]),interpolation=cv.INTER_LINEAR)
    return np.clip(m+np.clip(delta,-.18,.18)*np.clip(4*m*(1-m),0,1),0,1)


def donor_matte(old,t,a):
    if a>52:return edge_matte(old,n.late_matte(t-16/n.FPS))
    # Preserve the interior garment pattern; reject wall-like pixels only
    # near the authored outer edge, not holes across the entire subject.
    poly=np.zeros((270,480),np.uint8)
    cv.fillPoly(poly,[np.array(prior.OUTLINES[a],np.int32)],255)
    core=cv.erode(poly,cv.getStructuringElement(cv.MORPH_ELLIPSE,(15,15))).astype(np.float32)/255
    core=cv.GaussianBlur(core,(9,9),1.8)
    authored=cv.GaussianBlur(poly,(11,11),2.8).astype(np.float32)/255
    filtered=cv.resize(prior.donor_matte(old,t,a),(480,270),interpolation=cv.INTER_AREA)
    m=np.maximum(filtered,core*.96)*np.minimum(1,authored*1.12)
    return edge_matte(old,cv.resize(m,(n.W,n.H),interpolation=cv.INTER_LINEAR))


def apparition(f,old,t,a,b,opacity,dx):
    q=prior.blink(t,a,b)
    if q<=0:return f
    m=donor_matte(old,t,a)
    shift={5.8:.25,18.45:-.25,26.85:.27,35.45:-.29,52.55:-.19}[a]
    M=np.float32([[1,0,shift*n.W],[0,1,-12]])
    gray=cv.cvtColor(old,cv.COLOR_BGR2GRAY)
    # Preserve garment detail; earlier ghosts are pale, late distant ghost darker.
    donor=cv.convertScaleAbs(gray,alpha=.86,beta=4) if a>52 else cv.convertScaleAbs(gray,alpha=.70,beta=36)
    donor=cv.cvtColor(donor,cv.COLOR_GRAY2BGR)
    src=donor.astype(np.float32)*m[...,None]
    mask=cv.warpAffine(m,M,(n.W,n.H),borderMode=cv.BORDER_CONSTANT)
    pixels=cv.warpAffine(src,M,(n.W,n.H),borderMode=cv.BORDER_CONSTANT)
    strength=q*{5.8:.65,18.45:.56,26.85:.55,35.45:.62,52.55:.66}[a]
    return np.rint(f*(1-mask[...,None]*strength)+pixels*strength).clip(0,255).astype(np.uint8)


def panel(out,source,rect,progress,*,mono=False,offset=0):
    """Staggered reveal of an aspect-preserving moving image crop."""
    x,y,w,h=rect
    if progress<=0:return
    z=n.cover(source,w,h)
    if mono:z=cv.cvtColor(cv.cvtColor(z,cv.COLOR_BGR2GRAY),cv.COLOR_GRAY2BGR)
    reveal=max(1,min(w,round(w*(.48+.52*progress))))
    x+=round(offset*(1-progress));l=max(0,x);r=min(n.W,x+reveal);top=max(0,y);bottom=min(n.H,y+h)
    if r<=l or bottom<=top:return
    cv.rectangle(out,(max(0,l-4),max(0,top-4)),(min(n.W-1,r+3),min(n.H-1,bottom+3)),(141,153,140),1)
    roi=out[top:bottom,l:r];roi[:]=cv.addWeighted(roi,1-progress,z[top-y:bottom-y,l-x:r-x],progress,0)


def smooth(x):
    q=max(0.,min(1.,x));return q*q*(3-2*q)


def collage(f,old,style,alpha,t):
    a,b=next((a,b) for a,b,s in n.COLLAGES if s==style)
    local=t-a;exit=smooth((b-t)/.17)
    p=smooth(local/.20);s=smooth((local-.10)/.25);third=smooth((local-.20)/.23)
    out=cv.convertScaleAbs(f,alpha=.24)
    if style=='portrait':
        panel(out,f,(94,100,1312,738),p,offset=-35)
        panel(out,old[:,500:1400],(1356,230,430,670),s,mono=True,offset=35)
        cv.line(out,(96,874),(round(96+1110*p),874),(130,151,135),2)
    elif style=='contact':
        panel(out,f,(88,170,1456,819),p,offset=-30)
        panel(out,old[90:930,500:1430],(1390,74,390,414),s,mono=True,offset=30)
        n.mark(out,alpha,(1655,728),165,(112,191,110),.92*s)
    else:
        panel(out,f,(112,126,1184,790),p,offset=-30)
        panel(out,old[40:610,490:1390],(1340,126,450,346),s,mono=True,offset=35)
        panel(out,old[360:1020,560:1320],(1340,506,450,410),third,mono=True,offset=35)
        cv.line(out,(112,950),(round(112+1184*p),950),(130,151,135),2)
    return cv.addWeighted(f,1-exit,out,exit,0)


def frame_edit(f,old,t,alpha,title,intro):
    # Explicit callbacks avoid mutation of the shared native renderer's globals.
    ink=(112,191,110)
    for a,b,z in [(3.2,4.9,1.11),(11.,12.1,1.07),(16.2,17.5,1.06),(24.,25.1,1.08),(32.6,34.,1.08),(46.8,48.2,1.07)]:
        q=n.envelope(t,a,b,.20)
        if q:f=cv.warpAffine(f,cv.getRotationMatrix2D((n.W/2,n.H/2),0,1+(z-1)*q),(n.W,n.H),flags=cv.INTER_CUBIC)
    for a,b,c in [(3.15,4.95,(1.09,1.07,.91)),(13.90,15.45,(1.08,1.11,.90)),(49.6,51.3,(.94,1.15,.91))]:
        q=n.envelope(t,a,b,.25)
        if q:f=cv.multiply(f,tuple(float(1+(v-1)*q) for v in c)+(1.,))
    q=n.envelope(t,37.4,38.8,.25)
    if q:
        yy,xx=np.ogrid[:n.H,:n.W];gain=1-.22*q*(1-np.exp(-((xx/n.W-.49)**2/.20+(yy/n.H-.43)**2/.32)*3));f=np.rint(f*gain[...,None]).astype(np.uint8)
    for a,b,o,dx in n.GHOSTS:
        if a<t<b:f=apparition(f,old,t,a,b,o,dx)
    for a,b,s in n.COLLAGES:
        q=n.envelope(t,a,b,.13)
        if q:f=cv.addWeighted(f,1-q,collage(f,old,s,alpha,t),q,0)
    if t<3.1:
        q=n.envelope(t,-.2,3.1,.4);f=cv.convertScaleAbs(f,alpha=1-.09*q);n.mark(f,alpha,(960,400),340,intro,.94*q);n.paste(f,title,84,840,q)
    q=n.envelope(t,14.12,15.22,.17)
    if q:n.mark(f,alpha,(960,540),690,intro,.96*q)
    q=n.envelope(t,21.75,23.25,.20)
    if q:
        m=edge_matte(f,n.matte_at(t).astype(np.float32)/255)
        n.mark(f,alpha,(350,470),860,ink,.94*q,np.rint(m*255).astype(np.uint8))
    q=n.envelope(t,39.20,39.60,.08)
    if q:n.mark(f,alpha,(1560,254),260,intro,.86*q)
    q=n.envelope(t,49.86,51.03,.20)
    if q:n.mark(f,alpha,(960,450),760,ink,.90*q)
    return f
