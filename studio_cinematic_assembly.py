"""Compile reviewed picture replacements without changing the audio or time clock.

Independent overlays stay untouched. No filename or FFmpeg expressions accepted.
This path deliberately respects the existing 96-piece base timeline budget.
"""
import copy
import math


def assemble(base,layers,transitions,assets,edits,*,max_pieces=96):
    if not isinstance(edits,list) or not 1<=len(edits)<=max_pieces:
        raise ValueError('Choose reviewed picture edits within the base piece budget')
    def integer(x,lo,hi):
        if type(x) is not int or not lo<=x<=hi:raise ValueError('Invalid picture edit clock')
        return x
    total=base['frames'];occupied=[(l['at'],l['at']+l['length']) for l in layers if l['kind'] not in ('music','stem','sfx')]
    occupied.extend((t['at']-t['half'],t['at']+t['half']) for t in transitions)
    checked=[]
    for e in edits:
        if not isinstance(e,dict) or set(e)!={'asset','at','length','offset'}:raise ValueError('Invalid picture replacement fields')
        key=e['asset'];a=integer(e['at'],0,total-1);n=integer(e['length'],1,total-a)
        if not isinstance(key,str) or key=='source' or key not in assets or not assets[key].get('has_video') or assets[key].get('scene_direction'):raise ValueError('Invalid replacement picture asset')
        media=assets[key];count=math.floor(float(media['duration'])*30+1e-7);off=integer(e['offset'],0,count-n)
        lo,hi=media.get('approved_range',(0,count))
        if off<lo or off+n>hi:raise ValueError('Outside reviewed source range')
        if any(a<hi and a+n>lo for lo,hi in occupied):raise ValueError('Picture assembly overlaps a protected layer or transition')
        checked.append((a,a+n,key,off))
    checked.sort()
    if any(a[1]>b[0] for a,b in zip(checked,checked[1:])):raise ValueError('Picture replacement ranges overlap')
    # Keep every original piece boundary (including audio edits and transitions).
    # Reuse existing source-audio offset even when a new picture spans that boundary.
    out=[];cursor=0;idx=0
    for p in base['pieces']:
        end=cursor+p['length'];pos=cursor
        def fragment(lo,hi,picture=None):
            if hi<=lo:return
            delta=lo-cursor
            if picture is None:asset,start=p['asset'],p['start']+delta
            else:
                a,b,asset,offset=picture;start=offset+lo-a
            out.append({'asset':asset,'start':start,'length':hi-lo,'audio':p['audio'],'audio_start':p['audio_start']+delta if p['audio'] else 0})
            if len(out)>max_pieces:raise ValueError('Assembly exceeds the existing base piece budget')
        while idx<len(checked) and checked[idx][0]<end:
            e=checked[idx];a,b,_,_=e
            if b<=pos:idx+=1;continue
            if p['asset']!='source':raise ValueError('Assembly would overwrite previously edited base picture')
            lo=max(pos,a);hi=min(end,b)
            fragment(pos,lo);fragment(lo,hi,e);pos=hi
            if b<=end:idx+=1
            else:break
        fragment(pos,end);cursor=end
    if cursor!=total or idx!=len(checked) or sum(p['length'] for p in out)!=total:raise ValueError('Assembly clock mismatch')
    result=copy.deepcopy(base);result['pieces']=out
    result['changes']=list(base.get('changes',[]))[-95:]+[f'Assembled {len(checked)} reviewed picture ranges; original audio clock retained']
    return result
