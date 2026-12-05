"""Rural Nightmare: measured palette grammar and sparse musical accents.
Appearance classes describe pixels, not recognized people, places or actions.
"""
import math
import subprocess
import numpy as np

RATE=4
W,H=96,54


def active(profile):
    return (profile['primary']=='rural' and profile['blend']==0 or
            profile['secondary']=='rural' and profile['blend']==100 or
            profile['primary']==profile['secondary']=='rural')


def classify(frame):
    a=np.asarray(frame,dtype=np.float32);r,g,b=np.moveaxis(a,-1,0)
    l=.2126*r+.7152*g+.0722*b
    if np.percentile(l,99)<24:return 'dark'
    visible=np.maximum.reduce([r,g,b])>28
    den=max(1,np.count_nonzero(visible))
    red=np.count_nonzero(visible&(r>g+12)&(r>b+14))/den
    cyan=np.count_nonzero(visible&(b>r+14)&(g>r+10))/den
    if red>=.23 and red>cyan*1.6:return 'red'
    if cyan>=.23 and cyan>red*1.6:return 'cyan'
    return 'neutral'


def observe(path,seconds,cancel=lambda:None):
    seconds=min(480.,max(0.,float(seconds)))
    if seconds<=0:return []
    cancel()
    cmd=['ffmpeg','-v','error','-nostdin','-threads','2','-i',str(path),'-an','-t',str(seconds),'-vf',f'fps={RATE},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,format=rgb24','-frames:v',str(math.ceil(seconds*RATE)),'-threads','1','-f','rawvideo','pipe:1']
    result=subprocess.run(cmd,capture_output=True,timeout=150);cancel()
    if result.returncode or len(result.stdout)%(W*H*3):raise RuntimeError('Could not inspect Rural Nightmare footage')
    rows=[]
    for i,f in enumerate(np.frombuffer(result.stdout,np.uint8).reshape(-1,H,W,3)):
        if i%40==0:cancel()
        rows.append(classify(f))
    return rows


def palette(rows,start=0.,length=None):
    a=max(0,math.floor(start*RATE));b=len(rows) if length is None else max(a+1,math.ceil((start+length)*RATE))
    part=rows[a:b]
    if not part:return 'unknown'
    return max(('dark','red','cyan','neutral'),key=lambda k:part.count(k))


def plan(analysis,duration,profile,intensity='auto',fps=30):
    """Finite integer-frame plan, with breathing room and a protected closing hold."""
    total=round(duration*fps)
    if total<4:return []
    intro=min(round(3*fps),total//4);outro=total-min(round(2.5*fps),total//4)
    beats=analysis.get('beats',[]) if analysis.get('confidence',0)>=.5 else []
    anchors={round(t*fps):.35 for t in beats if 0<t<duration}
    for t in analysis.get('lyric_boundaries',[]):
        f=round(t*fps)
        if 0<f<total:anchors[f]=max(.78,anchors.get(f,0))
    for cue in analysis.get('cues',[]):
        t=round(cue['time']*fps);s=float(cue['strength'])
        if 0<t<total and s>=.68:anchors[t]=max(s,anchors.get(t,0))
    phrases=[(round(p['start']*fps),round(p['time']*fps)) for p in analysis.get('vocal_phrases',[]) if p.get('strength',0)>=.65]
    pace={'auto':1.,'calm':1.5,'medium':1.2,'hype':.75}.get(intensity,1.)
    cuts=[];at=0;last_accent=-100*fps;body=0
    while at<total:
        section='opening' if at<intro else 'ending' if at>=outro else 'body'
        boundary=intro if section=='opening' else outro if section=='body' else total
        energy=next((float(b['energy']) for b in analysis.get('bars',[]) if b['start']<=at/fps<b['end']),.5)
        if section=='ending':end=total;role='closing'
        else:
            target=(1.35 if section=='opening' else .62 if energy>=.65 else 1.1)*pace
            ideal=at+max(6,round(target*fps));minimum=at+max(5,round(.40*fps*pace));maximum=min(boundary,at+round(2.2*fps*pace))
            end=min(boundary,ideal);options=[f for f in anchors if minimum<=f<=maximum and abs(f-ideal)<=round(.35*fps) and not any(a<f<b for a,b in phrases)]
            if options:end=max(options,key=lambda f:(anchors[f]-.65*abs(f-ideal)/fps,-f))
            if any(a<end<b for a,b in phrases) and end!=boundary:
                edges=[v for a,b in phrases for v in (a,b) if minimum<=v<=maximum and not any(x<v<y for x,y in phrases)]
                if edges:end=min(edges,key=lambda v:abs(v-ideal))
            if boundary-end<max(4,round(.28*fps)):end=boundary
            end=max(at+1,end)
            role='establish' if section=='opening' else 'contrast' if body%5==3 else 'performance'
        accent=(section=='body' and end-at<=fps and at-last_accent>=8*fps and anchors.get(at,0)>=.85 and at>=intro+fps and at<=outro-fps)
        if accent:last_accent=at;role='accent'
        cuts.append(dict(start=at/fps,end=end/fps,strong=False,flash=False,energy=energy,section=section,direction_settings=profile['settings'],rural_role=role,rural_accent=accent))
        if section=='body':body+=1
        at=end
    return cuts


def source_rank(source,role):
    tone=palette(source.get('rural_palette',[]))
    preferred={'establish':'neutral','closing':'neutral','performance':'red','contrast':'cyan','accent':'cyan'}.get(role)
    color=0 if tone==preferred else 2 if tone in ('dark','unknown') else 1
    evidence=source.get('rural_role_evidence',{}).get('source_role','unknown')
    if role=='performance':return color+(0 if evidence=='person_candidate' else 2 if evidence=='not_detected' else 1)
    if role in ('establish','closing'):return color+(1 if evidence=='person_candidate' else 0)
    return color


def finish(segments,cuts,sources,profile):
    """Grade each selected source window, never shift synchronized picture or audio."""
    counts={};roles={};echoes=0;clock=0.;index=0
    for s in segments:
        while index+1<len(cuts) and clock>=cuts[index]['end']-.0005:index+=1
        c=cuts[index];at_cut=abs(clock-c['start'])<.002
        clock+=s['length']
        role=c.get('rural_role','performance');roles[role]=roles.get(role,0)+1
        if role=='closing':s['closing_hold']=True
        tone=palette(sources[s['source']].get('rural_palette',[]),s['start'],s['length']-s['hold']);counts[tone]=counts.get(tone,0)+1
        s['rural_palette']=tone;s['flash']=False;s['strong']=False
        if profile['grade']=='auto':
            local=dict(s.get('direction_settings') or profile['settings'])
            local.update({'red':dict(contrast=1.035,brightness=0.,saturation=.94,red=.008,blue=0.),'cyan':dict(contrast=1.045,brightness=0.,saturation=.90,red=0.,blue=.008),'neutral':dict(contrast=1.07,brightness=-.008,saturation=.76,red=0.,blue=.012),'dark':dict(contrast=1.,brightness=0.,saturation=1.,red=0.,blue=0.),'unknown':dict(contrast=1.,brightness=0.,saturation=1.,red=0.,blue=0.)}[tone])
            s['direction_settings']=local
        if profile['camera']=='auto':s['performance']='hold'
        if profile['accents']=='auto' and at_cut and c.get('rural_accent') and tone in ('neutral','cyan') and not s.get('motif_protected') and not s.get('closing_hold'):
            s['performance']='echo';echoes+=1
    return {'palettes':counts,'roles':roles,'echo_accents':echoes}


def limit_emblems(events,fps):
    """Keep explicitly chosen bookends; at most one accent per 20 seconds."""
    out=[];last=-20*fps
    for e in events:
        if e['role']!='accent':out.append(e);continue
        if e['at']-last>=20*fps:out.append(e);last=e['at']
    return out
