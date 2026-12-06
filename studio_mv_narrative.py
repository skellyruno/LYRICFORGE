"""Tempo-independent editorial cues and cautious shot evidence. No semantic labels from pixels or mixed audio."""
import math
import numpy as np

def acoustic_sections(samples,rate=11025):
    y=np.asarray(samples,dtype=np.float32)
    if y.ndim!=1 or rate!=11025 or len(y)>rate*481 or not np.isfinite(y).all():raise ValueError('Invalid narrative audio')
    hop=round(rate*.25);n=len(y)//hop
    if n<13:return []
    f=np.fft.rfftfreq(1024,1/rate);bands=[(25,180),(180,500),(500,1800),(1800,5000)]
    window=np.hanning(1024);rows=[]
    for i in range(n):
        a=y[i*hop:(i+1)*hop];spec=np.abs(np.fft.rfft(a[np.arange(0,len(a)-1023,512)[:,None]+np.arange(1024)]*window,axis=1))**2
        power=np.array([spec[:,(f>=lo)&(f<hi)].mean() for lo,hi in bands]);rms=np.sqrt(np.mean(a*a))
        rows.append(np.r_[np.log1p(100*np.sqrt(power/(power.sum()+1e-12))),np.log1p(100*rms)])
    x=np.asarray(rows);x/=np.maximum(.35,np.percentile(x,90,axis=0)-np.percentile(x,10,axis=0))
    novelty=np.zeros(n)
    for i in range(6,n-6):
        novelty[i]=max(np.linalg.norm(x[i-k:i].mean(0)-x[i:i+k].mean(0))/np.sqrt(x.shape[1]) for k in (4,6))
    threshold=max(.26,float(np.percentile(novelty[6:-6],91)))
    candidates=[i for i in range(6,n-6) if novelty[i]>=threshold and novelty[i]>=max(novelty[i-2:i+3])]
    selected=[]
    for i in sorted(candidates,key=lambda i:(-novelty[i],i)):
        if all(abs(i-j)>=12 for j in selected):selected.append(i)
    peak=max(threshold+.05,float(np.percentile(novelty,99)))
    return [dict(time=round(i*hop/rate,4),strength=round(float(np.clip(novelty[i]/peak,0,1)),3),kind='acoustic_section') for i in sorted(selected)]

def phrase_ends(words,duration):
    clean=[]
    for row in words[:10000]:
        try:
            start,end,p=float(row['start']),float(row['end']),float(row.get('probability',0))
            text=str(row.get('text','')).strip()
        except (TypeError,ValueError,KeyError):continue
        if text and all(map(math.isfinite,(start,end,p))) and 0<=start<end<=duration and .55<=p<=1:clean.append((start,end,text,p))
    clean.sort();groups=[];group=[]
    for word in clean:
        if group and word[0]<group[-1][1]-.05:continue
        if group and (word[0]-group[-1][1]>=.35 or group[-1][2].endswith(('.','!','?')) or word[1]-group[0][0]>6.):
            groups.append(group);group=[]
        group.append(word)
    if group:groups.append(group)
    return [dict(time=round(g[-1][1],4),start=round(g[0][0],4),strength=round(float(np.mean([w[3] for w in g])),3),kind='recognized_phrase') for g in groups if len(g)>=2 and g[-1][1]-g[0][0]>=.4]

def plan(analysis,duration,profile,intensity='auto',fps=30,*,opening='auto',ending='auto',ending_hold=0):
    from studio_mv_direction import resolve
    total=round(duration*fps)
    if total<4:return []
    width=min(6.,max(1.,duration*.1),duration*.25)
    intro_end,outro_start=round(width*fps),total-round(width*fps)
    if ending_hold:
        # Keep the opening and main body intact even on short songs.
        outro_start=total-min(round(ending_hold*fps),total//3)
    if not 0<intro_end<outro_start<total:intro_end,outro_start=total//4,total*3//4
    events={}
    for key,priority in [('cues',1),('narrative_sections',3),('vocal_phrases',4)]:
        for row in analysis.get(key,[]):
            frame=round(row['time']*fps);strength=float(row['strength'])
            if not 0<frame<total or strength<(.68 if key=='cues' else .35):continue
            candidate=(priority,strength,frame,key)
            if frame not in events or candidate>events[frame]:events[frame]=candidate
    candidates=sorted(events.values(),key=lambda r:r[2]);cuts=[];at=0;reason='opening'
    while at<total:
        section='opening' if at<intro_end else 'ending' if at>=outro_start else 'body'
        active=resolve(opening) if section=='opening' and opening!='auto' else resolve(ending) if section=='ending' and ending!='auto' else profile
        target=max(.8,min(4.,active['settings']['pace']*.9))
        if intensity!='auto':target*=dict(calm=1.6,medium=1.,hype=.65).get(intensity,1.)
        minimum=max(round(.55*fps),round(.55*target*fps));maximum=max(minimum+1,round(1.7*target*fps));ideal=at+round(target*fps)
        boundary=intro_end if section=='opening' else outro_start if section=='body' else total
        end=min(total,boundary,at+maximum);next_reason='section_boundary' if end==boundary else 'hold'
        options=[r for r in candidates if at+minimum<=r[2]<=end and not (r[0]<3 and any(p['start']*fps<r[2]<p['time']*fps for p in analysis.get('vocal_phrases',[])))]
        if options:
            best=max(options,key=lambda r:(r[0]*.85+r[1]-.8*abs(r[2]-ideal)/max(fps,maximum),-r[2]))
            end=best[2];next_reason=best[3]
        if boundary-end<round(.55*fps):end=boundary;next_reason='section_boundary'
        # A fallback hold, strong arrangement cue, or beat should not chop a
        # confidently recognized vocal phrase if an admissible edge exists.
        # Hard intro/outro boundaries and the bounded shot length still win.
        intervals=[]
        for p in analysis.get('vocal_phrases',[]):
            if p.get('strength',0)<.65:continue
            lo,hi=round(p['start']*fps),round(p['time']*fps)
            if lo<hi:intervals.append((lo,hi))
        phrases=[(lo,hi) for lo,hi in intervals if lo<end<hi]
        if phrases and end!=boundary:
            low=max(at+minimum,1);high=min(boundary,at+maximum,total)
            choices=[v for lo,hi in phrases for v in (lo,hi) if low<=v<=high and not any(a<v<b for a,b in intervals)]
            if choices:
                end=min(choices,key=lambda v:(abs(v-end),-v));next_reason='recognized_phrase_boundary'
        if section=='ending' and ending_hold:
            end=total
        if end<=at:end=min(total,at+max(1,minimum))
        sec=at/fps;energy=next((b['energy'] for b in analysis.get('bars',[]) if b['start']<=sec<b['end']),0.)
        cuts.append(dict(start=sec,end=end/fps,strong=reason=='cues',flash=False,energy=energy,section=section,direction_settings=active['settings'],reason=reason,closing_hold=bool(section=='ending' and ending_hold)))
        at=end;reason=next_reason
    return cuts

def visual_state(rows,start,length):
    a=[r for r in rows if start<=r['time']<start+length and 'luma' in r and 'highlight' in r]
    if not a:return 'unknown'
    med=float(np.median([r['luma'] for r in a]));hi=float(np.median([r['highlight'] for r in a]));p99=float(np.median([r.get('p99',r['highlight']) for r in a]))
    if med<5 and p99<24:return 'near_black'
    if med<24 and p99>=45 and hi<95:return 'selective_light'
    if med<24 and p99<45:return 'dim_uncertain'
    return 'visible'

def annotate_visual(segments,sources):
    counts={}
    for s in segments:
        state=visual_state(sources[s['source']].get('motion',[]),s['start'],s['length']-s['hold']);s['visual_state']=state;counts[state]=counts.get(state,0)+1
        if state in ('near_black','selective_light','dim_uncertain','unknown'):
            s['performance']='hold';s['flash']=False;s['tone']='none'
    return counts

def recognized_phrases(model,song,duration,cancel=lambda:None):
    segments,_=model.transcribe(str(song),word_timestamps=True,beam_size=3,best_of=1,temperature=0,vad_filter=False,condition_on_previous_text=False)
    words=[]
    for seg in segments:
        cancel()
        if getattr(seg,'no_speech_prob',0.)>.65:continue
        for word in seg.words or []:
            words.append(dict(text=word.word,start=word.start,end=word.end,probability=getattr(word,'probability',0.)))
        if len(words)>10000:break
    return phrase_ends(words,duration)
