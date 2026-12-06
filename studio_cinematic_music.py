"""R22: deterministic soundtrack analysis and review-only production planning."""
import math
import re
import subprocess
from pathlib import Path
import numpy as np
from studio_music_shot_clock import boundary

RATE=16000
HOP=160
FPS=30
MAX_SECONDS=600
STYLES={'performance':(3.0,('medium','close','wide','detail')),
        'narrative':(4.0,('wide','medium','detail','close')),
        'abstract':(2.0,('wide','detail','medium','close')),
        'analog_ritual':(4.8,('wide','medium','detail','close'))}


def features(samples):
    x=np.asarray(samples,dtype=np.float32)
    if x.ndim!=1 or not 0<len(x)<=RATE*MAX_SECONDS or not np.isfinite(x).all() or np.max(np.abs(x))>16:
        raise ValueError('Expected bounded finite 16kHz mono soundtrack')
    win=640;n=math.ceil(len(x)/HOP)
    windows=np.lib.stride_tricks.sliding_window_view(np.pad(x,(win//2,win//2)),win)[::HOP][:n]
    out=np.empty((n,4));flux=np.zeros(n);previous=None
    for i in range(0,n,512):
        f=windows[i:i+512];mag=np.abs(np.fft.rfft(f*np.hanning(win),axis=1))/win
        out[i:i+len(f),0]=np.sqrt(np.mean(f*f,axis=1))
        for j,(a,b) in enumerate(((1,10),(10,80),(80,321)),1):
            out[i:i+len(f),j]=np.sqrt(np.sum(mag[:,a:b]**2,axis=1))
        spec=np.log1p(mag*200)
        delta=np.maximum(np.diff(spec,axis=0,prepend=spec[:1] if previous is None else previous),0)
        flux[i:i+len(f)]=delta[:,1:12].mean(axis=1)*.5+delta[:,12:80].mean(axis=1)*.3+delta[:,80:].mean(axis=1)*.2
        previous=spec[-1:]
    return out,flux


def fixed_rhythm(flux):
    if len(flux)<400 or np.max(flux)<.001:return {'bpm':None,'confidence':0.,'beats':[]}
    # Periodicity over an explicit 60–180 BPM interval. Do not invent a grid for noise.
    centered=np.maximum(flux-np.median(flux),0)
    smooth=np.convolve(centered,[.08,.22,.4,.22,.08],mode='same')
    norm=float(smooth@smooth)
    if norm<1e-9:return {'bpm':None,'confidence':0.,'beats':[]}
    # Interpolate the period rather than rounding a 160 BPM beat to 37 or 38 hops.
    ac=np.array([float(smooth[lag:]@smooth[:-lag])/norm for lag in range(32,102)])
    peaks=[]
    for i in range(1,len(ac)-1):
        if ac[i]<max(ac[i-1],ac[i+1]):continue
        den=ac[i-1]-2*ac[i]+ac[i+1]
        delta=float(np.clip(.5*(ac[i-1]-ac[i+1])/den,-.5,.5)) if den<-1e-12 else 0.
        lag=i+32+delta
        if 33<=lag<=100.5:peaks.append((lag,float(ac[i]-.25*(ac[i-1]-ac[i+1])*delta)))
    if not peaks:return {'bpm':None,'confidence':0.,'beats':[]}
    best=max(s for _,s in peaks)
    # Prefer the fundamental short period when integer multiples are nearly tied.
    lag,confidence=min((p for p in peaks if p[1]>=best*.94),key=lambda p:p[0])
    if confidence<.22:return {'bpm':None,'confidence':round(max(0.,confidence),3),'beats':[]}
    beats=[];threshold=max(.001,float(np.percentile(centered,99))*.08)
    # Re-anchor every eight seconds to prevent tiny tempo errors from accumulating.
    for begin in range(0,len(flux),800):
        end=min(len(flux),begin+800);idx=np.arange(max(0,begin-100),min(len(flux),end+100))
        phase=np.bincount(np.rint(idx%lag).astype(int),weights=centered[idx],minlength=math.ceil(lag)+1)
        start=float(np.argmax(phase));first=math.floor((begin-start)/lag)
        for i in np.arange(start+first*lag,end+lag,lag):
            j0=round(i);lo=max(begin,j0-5);hi=min(end,j0+6)
            if lo>=hi:continue
            j=lo+int(np.argmax(centered[lo:hi]))
            if centered[j]<threshold:continue
            f=round(j*.3)
            if not beats or f-beats[-1]>=lag*.15:beats.append(f)
    return {'bpm':round(6000/lag,2),'confidence':round(confidence,3),'beats':sorted(set(beats))}


def rhythm(flux):
    """Keep the stable global grid unless strong onsets prove changing tempo.

    Dense subdivisions, weak/irregular onsets and ambiguous octave changes
    fall back to the original estimator rather than inventing a variable grid.
    """
    fixed=fixed_rhythm(flux)
    if len(flux)<1600:return fixed
    centered=np.maximum(flux-np.median(flux),0)
    threshold=max(.001,float(np.percentile(centered,99))*.18)
    peaks=[]
    for j in np.flatnonzero((centered[1:-1]>=centered[:-2]) & (centered[1:-1]>centered[2:]) & (centered[1:-1]>=threshold))+1:
        j=int(j)
        if peaks and j-peaks[-1]<20:
            if centered[j]>centered[peaks[-1]]:peaks[-1]=j
        else:peaks.append(j)
    if len(peaks)<24:return fixed
    p=np.asarray(peaks);d=np.diff(p);regular=(d>=33)&(d<=101)
    if regular.mean()<.88:return fixed
    valid=d[regular];low,high=np.percentile(valid,[15,85])
    if high/low<1.11 or high/low>1.85:return fixed
    # Onsets must form long locally coherent runs, not random dense notes.
    adjacent=regular[:-1]&regular[1:]
    if not np.any(adjacent) or np.mean(np.abs(np.diff(d)[adjacent])/np.maximum(d[:-1][adjacent],1)<.13)<.86:return fixed
    evidence=[];checked=0
    for begin in range(0,len(flux),400):
        end=min(len(flux),begin+600);rows=d[(p[:-1]>=begin)&(p[1:]<end)&regular]
        if len(rows)<5:continue
        # A crossing window may straddle a genuine tempo change; do not force it.
        med=float(np.median(rows));iqr=float(np.percentile(rows,75)-np.percentile(rows,25))
        if iqr/med>.18:continue
        checked+=1;local=fixed_rhythm(flux[begin:end]);bpm=6000/med
        if local['bpm'] is not None and local['confidence']>=.32 and abs(local['bpm']-bpm)/bpm<=.08:
            evidence.append({'start':round(begin*.3),'end':round(end*.3),'bpm':round(bpm,2),'confidence':local['confidence']})
    if checked<3 or len(evidence)<3 or len(evidence)/checked<.72:return fixed
    tempos=[r['bpm'] for r in evidence]
    if max(tempos)/min(tempos)<1.11:return fixed
    # Only keep observed onset peaks with a locally plausible adjacent beat;
    # no invented tail beats or interpolation across a silence gap.
    keep=np.r_[regular,False]|np.r_[False,regular]
    beats=sorted({round(int(j)*.3) for j in p[keep]})
    return {'bpm':round(float(6000/np.median(valid)),2),'confidence':round(float(np.mean([r['confidence'] for r in evidence])),3),'beats':beats,'tempo_mode':'adaptive','tempo_segments':evidence}


def plan(samples,style='narrative',lyrics=()):
    if style not in STYLES:raise ValueError('Unknown production style')
    e,flux=features(samples);total=max(1,round(len(samples)/RATE*FPS));r=rhythm(flux);r['beats']=[f for f in r['beats'] if f<total]
    if len(lyrics)>1000:raise ValueError('Too many timed lyric lines')
    last=0;lines=[]
    for line in lyrics:
        if not isinstance(line,dict) or set(line)!={'start','end','text'}:raise ValueError('Invalid timed lyric line')
        a,b,txt=line['start'],line['end'],line['text']
        if type(a) is not int or type(b) is not int or not last<=a<b<=total or not isinstance(txt,str) or not 0<len(txt.strip())<=500:raise ValueError('Invalid lyric timing or text')
        lines.append(dict(start=a,end=b,text=txt));last=b
    # Compare half-second spectral/energy summaries on opposite sides of a candidate boundary.
    db=20*np.log10(np.maximum(e,1e-5));scale=np.maximum(np.percentile(db,90,axis=0)-np.percentile(db,10,axis=0),12)
    v=np.clip((db-np.percentile(db,10,axis=0))/scale,0,1)
    blocks=np.array([v[i:i+50].mean(axis=0) for i in range(0,len(v),50)])
    candidates=[]
    for i in range(2,len(blocks)-1):
        novelty=float(np.linalg.norm(blocks[i-2:i].mean(axis=0)-blocks[i:i+2].mean(axis=0))/2)
        if novelty>=.30:candidates.append((novelty,i*15))
    cuts=[0,total]
    for strength,f in sorted(candidates,key=lambda z:(-z[0],z[1])):
        if min(abs(f-c) for c in cuts)>=90 and len(cuts)<65:cuts.append(f)
    cuts.sort();sections=[];signatures=[]
    for i,(a,b) in enumerate(zip(cuts,cuts[1:])):
        part=v[round(a/0.3):max(round(a/0.3)+1,round(b/0.3))];sig=part.mean(axis=0)
        activity=float(sig.mean());repeat=None
        for j,old in enumerate(signatures):
            if j<i-1 and np.linalg.norm(sig-old)<.12:repeat=j+1;break
        signatures.append(sig)
        sections.append({'id':i+1,'start':a,'end':b,'activity':round(activity,3),'similar_to':repeat})
    # Choose cut opportunities near rhythmic accents or supplied lyric boundaries.
    base,framing=STYLES[style];shots=[]
    anchors={f for f in r['beats'] if 0<f<total}|{l['end'] for l in lines}
    for sec in sections:
        a,b=sec['start'],sec['end'];p=a
        desired=round(FPS*base*(1.25-.55*sec['activity']))
        while p<b:
            target=boundary(p,b,desired,anchors,lines)
            shots.append({'id':len(shots)+1,'section':sec['id'],'start':p,'end':target,'framing':framing[len(shots)%len(framing)],'motion':('restrained','flow','accent')[min(2,int(sec['activity']*3))], 'review_lyric_split':any(l['start']<target<l['end'] for l in lines)})
            p=target
    # Shared, deterministic 30fps effect controls, independent of the rendering backend.
    pos=np.minimum(np.arange(total)*100/FPS,len(e)-1)
    controls=np.column_stack([np.interp(pos,np.arange(len(e)),v[:,i]) for i in range(4)])
    beat=np.zeros(total)
    for f in r['beats']:
        if f<total:beat[f:min(f+8,total)]=np.maximum(beat[f:min(f+8,total)],np.exp(-np.arange(min(8,total-f))/2.5))
    # No strobe or extreme camera shake. Values are suggestions, not applied effects.
    effects=np.round(np.column_stack((1+.035*beat+.025*controls[:,1],.15*controls[:,3],.08*controls[:,2],beat)),4)
    return {'schema':1,'fps':FPS,'frames':total,'style':style,'rhythm':r,'sections':sections,'shots':shots,'lyrics':lines,
            'effect_channels':['scale','glow','chromatic','beat_pulse'],'effect_frames':effects.tolist(),
            'notice':'Estimated tempo, section similarity and shot proposals; no semantic or lyric alignment inference. No edits applied.'}


def lrc_lines(text,frames,source_offset=0):
    """Import authored line starts; end times are estimates, not forced alignment."""
    if not isinstance(text,str) or len(text)>80000:raise ValueError('Timed lyrics exceed import budget')
    entries={};shift=0;seen_offset=False
    stamp=re.compile(r'\[(\d{1,3}):([0-5]\d)(?:[.:](\d{1,3}))?\]')
    for line in text.splitlines():
        line=line.strip().lstrip('\ufeff')
        if not line:continue
        meta=re.fullmatch(r'\[offset:([+-]?\d{1,6})\]',line,re.I)
        if meta:
            if seen_offset:raise ValueError('Duplicate LRC offset')
            shift=int(meta[1]);seen_offset=True;continue
        if re.fullmatch(r'\[(?:ar|al|ti|au|by|re|ve|length):[^\]]*\]',line,re.I):continue
        times=[]
        while (m:=stamp.match(line)):
            fraction=float('0.'+m[3]) if m[3] else 0.
            times.append(int(m[1])*60+int(m[2])+fraction);line=line[m.end():]
        if not times:raise ValueError('Expected LRC line timestamps [mm:ss.xx]')
        if len(line.strip())>500 or re.search(r'<\d+:\d+',line):raise ValueError('Use line-timed LRC; enhanced word tags are not supported yet')
        for t in times:
            f=round(t*FPS)
            if f in entries and entries[f]!=line.strip():raise ValueError('Conflicting LRC lines at the same time')
            entries[f]=line.strip()
            if len(entries)>1000:raise ValueError('Too many timed lyric lines')
    starts=sorted(entries);out=[];delta=round(shift*FPS/1000)-source_offset
    for i,f in enumerate(starts):
        end=starts[i+1] if i+1<len(starts) else f+120
        a=max(0,f+delta);b=min(frames,end+delta)
        if a<b and entries[f]:out.append(dict(start=a,end=b,text=entries[f]))
    return out


def sequence_plan(state,assets,layer_id,style='narrative',lyrics=(),*,lrc=''):
    layers=[x for x in state['layers'] if x['id']==layer_id and x['kind'] in ('music','stem') and x['gain']>0]
    if len(layers)!=1:raise ValueError('Select a non-muted soundtrack layer')
    x=layers[0];seconds=x['length']/FPS
    if not 0<seconds<=MAX_SECONDS:raise ValueError('Select a soundtrack range of at most ten minutes')
    p=Path(assets[x['asset']]['path']);before=p.stat()
    if not p.is_file() or p.is_symlink():raise ValueError('Invalid soundtrack')
    try:raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',f"{x['offset']/FPS:.9f}",'-i',str(p.resolve()),'-t',f'{seconds:.9f}','-map','0:a:0','-vn','-ac','1','-ar',str(RATE),'-f','f32le','-'],timeout=90)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:raise ValueError('Soundtrack analysis failed') from exc
    after=p.stat()
    if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino):raise ValueError('Soundtrack changed during analysis')
    data=np.frombuffer(raw,dtype='<f4');n=round(seconds*RATE)
    if abs(len(data)-n)>320:raise ValueError('Soundtrack source duration mismatch')
    data=np.pad(data[:n],(0,max(0,n-len(data))))
    if lrc and lyrics:raise ValueError('Supply LRC or explicit lyric ranges, not both')
    if lrc:lyrics=lrc_lines(lrc,x['length'],x['offset'])
    result=plan(data,style,lyrics)
    if lrc:result['lyric_timing']='Imported LRC starts; ends estimated from next line (last line up to four seconds).'
    elif lyrics:result['lyric_timing']='Supplied excerpt-relative lyric ranges; review against the audio.'
    result.update(timeline_start=x['at'],source_offset=x['offset'],layer=layer_id,asset=x['asset'])
    return result


def cutaway_actions(result,state,assets,*,quality_scan=None,finish=False):
    """At most six non-overlapping, reviewable picture layers using existing media.
    Camera keys approximate the shared scale envelope on the source frame clock.
    """
    occupied=[(l['at'],l['at']+l['length']) for l in state['layers'] if l['kind'] not in ('music','stem','sfx')]
    occupied.extend((t['at']-t['half'],t['at']+t['half']) for t in state.get('transitions',[]))
    ids={l['id'] for l in state['layers']};actions=[];used=set()
    candidates=[]
    for k,a in sorted(assets.items()):
        if k=='source' or not a.get('has_video') or a.get('music') or a.get('scene_direction'):continue
        length=math.floor(float(a['duration'])*FPS+1e-7)
        lo,hi=a.get('approved_range',(0,length));hi=min(hi,length)
        if 0<=lo<hi:candidates.append((k,lo,hi))
    from studio_analog_direction import environment_match
    analog_style=result.get('style')=='analog_ritual'
    if analog_style:candidates.sort(key=lambda c:(not environment_match(assets[c[0]]),c[0]))
    measured={};evidence=[];palette={}
    if quality_scan is not None:
        # Reuse the approved-range scanner, once per candidate, with a hard asset budget.
        max_shot=min(180,max((s['end']-s['start'] for s in result['shots']),default=0))
        for k,lo,hi in candidates[:6]:
            n=min(max_shot,hi-lo)
            if n<24:continue
            try:rows=quality_scan({**assets[k],'approved_range':(lo,hi)},n)
            except (ValueError,OSError,RuntimeError,subprocess.TimeoutExpired):continue
            valid=[(float(q),int(off)) for q,off in rows if math.isfinite(q) and .35<=q<=1 and type(off) is int and lo<=off<=hi-n]
            if valid:
                q,off=max(valid,key=lambda row:(row[0],-row[1]));measured[k]=(q,off,n)
    if analog_style and measured:
        from studio_analog_palette import gallery,samples,compare
        refs=gallery(state,assets)
        if refs:
            for k,(_,off,n) in measured.items():
                value=compare(samples(assets[k],off,n),refs)
                if value is not None:palette[k]=value
    for s in result['shots']:
        if len(actions)>=min(6,max(0,12-len(state['layers']))):break
        if s['review_lyric_split']:continue
        a=result['timeline_start']+s['start'];b=result['timeline_start']+s['end'];n=b-a
        if n<24 or b>state['base']['frames'] or any(a<hi and b>lo for lo,hi in occupied):continue
        choices=[(k,lo,hi) for k,lo,hi in candidates if hi-lo>=n and k not in used]
        if quality_scan is not None:
            choices=[(k,measured[k][1],measured[k][1]+measured[k][2]) for k,lo,hi in choices if k in measured and measured[k][2]>=n]
        if not choices:continue
        k,lo,hi=min(choices,key=lambda q:(-(measured[q[0]][0] if quality_scan is not None else 0.)-(.10*environment_match(assets[q[0]])+.12*palette.get(q[0],0.) if analog_style and s['framing'] in ('wide','detail') else 0.),q[2]-q[1]-n,q[0]));used.add(k)
        if quality_scan is not None:evidence.append({'asset':k,'quality':measured[k][0],'offset':lo,'length':n,'at':a,**({'palette_similarity':palette[k]} if k in palette else {})})
        ident=next((f'production-{i}' for i in range(1,100) if f'production-{i}' not in ids),None)
        if ident is None:break
        ids.add(ident)
        # Preserve start/end and choose strongest separated musical pulses (8-key limit).
        scale=np.asarray(result['effect_frames'])[s['start']:s['end'],0];marks=[0,n-1]
        for i in sorted(range(1,n-1),key=lambda i:(-scale[i],i)):
            if len(marks)>=8:break
            if scale[i]>1.015 and min(abs(i-j) for j in marks)>=6:marks.append(i)
        zoom={'wide':1.,'medium':1.045,'detail':1.1,'close':1.08}[s['framing']]
        keys=[{'frame':lo+i,'zoom':round(float(zoom*scale[i]),4),'x':.5,'y':.5,'ease':'smooth'} for i in sorted(marks)]
        layer={'id':ident,'kind':'visual','asset':k,'at':a,'length':n,'offset':lo,'fade':0,'camera':keys}
        if finish:
            values=np.asarray(result['effect_frames'])[s['start']:s['end'],1:3];marks=[0,n-1]
            # Highest interpolation error first, with endpoints retained and bounded keys.
            while len(marks)<16:
                best=(0.,None)
                for l,r in zip(sorted(marks),sorted(marks)[1:]):
                    if r-l<2:continue
                    t=np.arange(1,r-l)/(r-l);t=t*t*(3-2*t)
                    expected=values[l]+t[:,None]*(values[r]-values[l]);err=np.max(np.abs(values[l+1:r]-expected),axis=1)
                    j=int(np.argmax(err));score=float(err[j])
                    if score>best[0]:best=(score,l+j+1)
                if best[0]<.008 or best[1] is None:break
                marks.append(best[1])
            layer['effects']=[{'frame':lo+i,'glow':round(float(values[i,0]),4),'chromatic':round(float(values[i,1]),4)} for i in sorted(marks)]
        actions.append({'op':'put','layer':layer})
    if quality_scan is not None:result['take_evidence']=evidence
    return actions
