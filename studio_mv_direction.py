"""Composable music-video directions; numeric presets, not learned models."""
import math

PROFILES={
 'original':dict(label='Original',pace=2.,zoom=.14,secondary_zoom=.06,punch=.35,contrast=1.,brightness=0.,saturation=1.,red=0.,blue=0.,accent=0.),
 'golden':dict(label='Golden Hour Cinema',pace=1.65,zoom=.075,secondary_zoom=.035,punch=.18,contrast=1.10,brightness=-.025,saturation=.88,red=.035,blue=-.055,accent=.025),
 'noir':dict(label='Underground Noir',pace=.75,zoom=.18,secondary_zoom=.08,punch=.55,contrast=1.19,brightness=-.035,saturation=.82,red=.025,blue=.045,accent=.075),
 'clean':dict(label='Clean Performance',pace=2.5,zoom=.035,secondary_zoom=.015,punch=.12,contrast=1.02,brightness=0.,saturation=1.,red=0.,blue=0.,accent=0.),
 'kinetic':dict(label='Kinetic Performance',pace=.55,zoom=.20,secondary_zoom=.10,punch=.65,contrast=1.08,brightness=0.,saturation=1.06,red=0.,blue=0.,accent=.06),
}
AXES={'camera':('zoom','secondary_zoom','punch'),'grade':('contrast','brightness','saturation','red','blue'),'accents':('accent',)}

def resolve(primary='original',secondary='original',blend=0,*,camera='auto',grade='auto',accents='auto'):
    if primary not in PROFILES or secondary not in PROFILES:raise ValueError('Unknown music-video direction')
    if type(blend) not in (int,float) or not math.isfinite(blend) or not 0<=blend<=100:raise ValueError('Direction blend must be 0–100')
    t=blend/100
    a,b=PROFILES[primary],PROFILES[secondary]
    settings={k:round(a[k]*(1-t)+b[k]*t,6) for k in a if k!='label'}
    for axis,choice in [('camera',camera),('grade',grade),('accents',accents)]:
        if choice=='auto':continue
        if choice=='off':values=dict(PROFILES['original'],zoom=0.,secondary_zoom=0.,punch=0.,accent=0.)
        elif choice in PROFILES:values=PROFILES[choice]
        else:raise ValueError('Unknown '+axis+' override')
        for k in AXES[axis]:settings[k]=values[k]
    legacy=(primary==secondary=='original' or primary=='original' and blend==0 or secondary=='original' and blend==100) and camera==grade==accents=='auto'
    return {'primary':primary,'secondary':secondary,'blend':blend,'camera':camera,'grade':grade,'accents':accents,'legacy':legacy,'settings':settings}

def plan(analysis,duration,profile,intensity='auto',fps=30):
    import studio_beat as beat
    if profile['legacy']:return beat.plan_cuts(analysis,duration,'medium' if intensity=='auto' else intensity)
    beats=analysis.get('beats',[])
    if len(beats)<8:return []
    pace=profile['settings']['pace']
    if intensity!='auto':
        if intensity not in beat.INTENSITY:raise ValueError('Unknown cut speed')
        fast,slow=beat.INTENSITY[intensity]
    else:fast,slow=pace,pace*1.7
    total=round(duration*fps)
    grid=sorted(set([0,total]+[max(0,min(total,round(t*fps))) for t in beats]+[max(0,min(total,round((a+b)*fps/2))) for a,b in zip(beats,beats[1:])]))
    period=(beats[-1]-beats[0])/(len(beats)-1)
    if period<=0:return []
    bars=analysis.get('bars',[]);energies=sorted(b['energy'] for b in bars);threshold=energies[len(energies)//2] if energies else .5
    cuts=[];at=0;prev_loud=False;carry=0.
    while at<total:
        sec=at/fps
        energy=next((b['energy'] for b in bars if b['start']<=sec<b['end']),0.)
        loud=energy>=threshold
        ideal=(fast if loud else slow)*period*fps+carry
        candidates=[v for v in grid if v>=at+max(4,round(.15*fps))]
        if not candidates:
            if cuts:cuts[-1]['end']=total/fps
            break
        end=min(candidates,key=lambda v:abs(v-(at+ideal)))
        if total-end<max(4,round(.15*fps)):end=total
        carry=max(-period*fps/2,min(period*fps/2,ideal-(end-at)))
        strong=any(abs(sec-t)<=1/fps for i,t in enumerate(beats) if (i-analysis.get('downbeat',0))%4==0)
        cuts.append({'start':at/fps,'end':end/fps,'strong':strong,'flash':loud and not prev_loud,'energy':energy,'beats':round((end-at)/fps/period,2)})
        prev_loud=loud;at=end
    return cuts

def filters(s):
    out=[]
    if (s['contrast'],s['brightness'],s['saturation'])!=(1.,0.,1.):
        out.append(f"eq=contrast={s['contrast']:.6f}:brightness={s['brightness']:.6f}:saturation={s['saturation']:.6f}")
    if s['red'] or s['blue']:
        out.append(f"colorbalance=rs={s['red']:.6f}:bs={s['blue']:.6f}:rm={s['red']*.5:.6f}:bm={s['blue']*.5:.6f}")
    return out
