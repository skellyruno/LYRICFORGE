"""Shot-specific After Dark refinements. All coordinates are authored, not inferred pose."""
import cv2 as cv
import numpy as np
import render_native as n
# Five reviewed donor silhouettes. Contours are in the source's 480 x 270 review space.
# Broad silhouettes only: no claim of hair or finger-level extraction.
OUTLINES={
 5.8: [(157,23),(202,20),(233,35),(255,78),(258,120),(272,163),(269,214),(250,270),(172,270),(169,218),(147,183),(143,144),(151,99),(143,69)],
 18.45:[(209,31),(319,5),(337,87),(331,165),(304,199),(308,270),(223,270),(225,220),(195,185),(185,135),(188,94),(173,58)],
 26.85:[(154,19),(225,0),(290,8),(308,57),(308,125),(315,164),(300,220),(301,270),(168,270),(159,227),(139,210),(128,175),(135,123),(140,78)],
 35.45:[(209,17),(258,0),(294,10),(307,54),(316,105),(325,150),(315,191),(300,220),(312,270),(209,270),(204,228),(195,186),(196,131),(204,92)],
}

def blink(t,a,b):
    # Each apparition has brief visible pulses with a very short ramp, no full-screen flash.
    local=t-a
    return n.envelope(t,a,b,.10)*max(n.envelope(local,-.02,.21,.055),.08*n.envelope(local,.19,.33,.05),n.envelope(local,.30,.49,.06),n.envelope(local,.59,b-a+.02,.065))

def donor_matte(old,t,a):
    if a>52:return n.late_matte(t-16/n.FPS)
    s=cv.resize(old,(480,270),interpolation=cv.INTER_AREA)
    m=np.zeros((270,480),np.uint8);cv.fillPoly(m,[np.array(OUTLINES[a],np.int32)],255)
    # Lower wall is distinctly brighter than the dark clothing: softly suppress bright background
    # with a local wall reference. Keep the upper outline soft and preserve clothing texture.
    gray=cv.cvtColor(s,cv.COLOR_BGR2GRAY).astype(np.float32)
    soft=cv.GaussianBlur(m,(11,11),2.8).astype(np.float32)/255
    lower=np.clip((np.arange(270,dtype=np.float32)[:,None]-130)/25,0,1)
    ref=np.median(gray[145:202,65:115]); wall=np.clip((gray-(ref-27))/24,0,1)*lower
    soft*=1-wall*.94
    soft=cv.GaussianBlur(soft,(5,5),1.0)
    return cv.resize(soft,(n.W,n.H),interpolation=cv.INTER_LINEAR)

def apparition(f,old,t,a,b,opacity,dx):
    q=blink(t,a,b)
    if q<=0:return f
    m=donor_matte(old,t,a)
    # Prefer separated figures rather than doubles sitting directly on the original performer.
    shift={5.8:.25,18.45:-.25,26.85:.27,35.45:-.29,52.55:-.19}[a]
    M=np.float32([[1,0,shift*n.W],[0,1,-12]])
    # Premultiplied interpolation avoids a rectangle of shifted background leaking around alpha.
    donor=cv.cvtColor(old,cv.COLOR_BGR2GRAY);donor=cv.cvtColor(donor,cv.COLOR_GRAY2BGR)
    donor=cv.convertScaleAbs(donor,alpha=.77,beta=4)
    src=donor.astype(np.float32)*m[...,None]
    mask=cv.warpAffine(m,M,(n.W,n.H),flags=cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
    pixels=cv.warpAffine(src,M,(n.W,n.H),flags=cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
    strength=q*({5.8:.60,18.45:.47,26.85:.48,35.45:.66,52.55:.66}[a])
    return np.rint(f*(1-mask[...,None]*strength)+pixels*strength).clip(0,255).astype(np.uint8)

def collage(f,old,style,alpha):
    # Keep the approved framing hierarchy, but use an asymmetric negative-space layout,
    # and make the supporting image a narrow portrait rather than two similar wide images.
    out=cv.convertScaleAbs(f,alpha=.28)
    if style=='portrait':
        n.panel(out,f,(104,130,1280,720));n.panel(out,old[:,560:1340],(1340,220,430,644),True)
        cv.line(out,(104,884),(1210,884),(125,142,128),2)
    elif style=='contact':
        n.panel(out,f,(148,176,1408,792));n.panel(out,old[70:920,510:1430],(1388,80,360,430),True)
        n.mark(out,alpha,(1668,712),172,(112,191,110),.92)
    else:
        n.panel(out,f,(116,144,1170,770));n.panel(out,old[40:610,490:1390],(1320,144,452,338),True)
        n.panel(out,old[360:1020,560:1320],(1320,510,452,404),True)
        cv.line(out,(116,952),(1170,952),(125,142,128),2)
    return out
