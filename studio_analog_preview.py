"""Read-only actual optical frame comparison on a bounded visible-source window."""
import subprocess
import tempfile
from pathlib import Path
from threading import BoundedSemaphore
from studio_media_probe import stamp
import studio_analog_ritual as analog
import studio_edit as edit

SLOTS=BoundedSemaphore(2)


def segments(state,lo,hi):
    if analog.overlap(lo,hi,analog.protected(state)):
        raise ValueError('Preview overlaps protected graphics or transitions')
    from studio_visual_review_plan import visible_ranges
    visual=[x for x in state['layers'] if x['kind']=='visual']
    relevant=[x for x in visual if x['at']<hi and lo<x['at']+x['length']]
    if any('camera' in x or 'effects' in x or x.get('fade_in',x.get('fade',0)) or x.get('fade_out',x.get('fade',0)) for x in relevant):
        raise ValueError('Preview requires unmodified opaque picture ranges; use final sequence render for complex layers')
    def interval(x):return x['at'],x['at']+x['length']
    def add(a,b,key,offset,occupied):
        return [(l,r,key,offset+l-a) for l,r in visible_ranges(max(lo,a),min(hi,b),occupied)]
    out=[];cursor=0
    for p in state['base']['pieces']:
        end=cursor+p['length'];out+=add(cursor,end,p['asset'],p['start'],[interval(x) for x in relevant]);cursor=end
    for i,x in enumerate(relevant):out+=add(x['at'],x['at']+x['length'],x['asset'],x['offset'],[interval(y) for y in relevant[i+1:]])
    out.sort();cursor=lo
    for a,b,*_ in out:
        if a!=cursor:raise ValueError('Incomplete preview picture coverage')
        cursor=b
    if cursor!=hi or len(out)>12:raise ValueError('Unsupported preview picture coverage')
    return out


def compare(state,assets,treatment,index):
    cfg=analog.validate(treatment,state['base']['frames'])
    if type(index) is not int or not 0<=index<len(cfg['events']):raise ValueError('Choose a valid optical event')
    event=cfg['events'][index];at=event['at'];n=event['length'];mid=at+n//2
    # Echo needs up to 12 earlier frames to match its production buffer.
    lo=max(0,at-12) if event['kind']=='echo' else at;hi=mid+1
    rows=segments(state,lo,hi);w,h=480,270;args=[];parts=[];versions=[]
    if not SLOTS.acquire(blocking=False):raise ValueError('Optical preview busy; try again')
    try:
        for i,(a,b,key,offset) in enumerate(rows):
            v=stamp(assets[key]['path']);versions.append(v)
            args+=['-threads','1','-ss',f'{offset/30:.9f}','-i',v[0]]
            parts.append(f'[{i}:v]fps=30,scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,trim=end_frame={b-a},settb=1/30,setpts=N[seg{i}]')
        joined=''.join(f'[seg{i}]' for i in range(len(rows)))
        parts.append(joined+(f'concat=n={len(rows)}:v=1:a=0' if len(rows)>1 else 'null')+',settb=1/30,setpts=N,split[before][preview]')
        # Keep the same procedural seed for the selected optical cue. The
        # preview is isolated; grain and earlier compositing history may vary.
        active=[e for e in cfg['events'] if not analog.overlap(e['at'],e['at']+e['length'],analog.protected(state))]
        if event not in active:raise ValueError('Optical event is protected')
        local={**event,'at':at-lo};local_cfg={**cfg,'seed':(cfg['seed']+active.index(event))%1000000,'events':[local]}
        if any(x['kind'] in ('title','tracked','participant','editorial') or x['id'].startswith('ritual-emblem-') for x in state['layers']):local_cfg['matte']=False
        # Density validation refers to a film, not this short review window.
        preview_state={'base':{'frames':max(3*n,local['at']+n)},'layers':[],'transitions':[],'analog_ritual':local_cfg}
        with tempfile.TemporaryDirectory(prefix='analog-preview-') as tmp:
            tmp=Path(tmp);extra,filters,label,_=analog.graph(preview_state,'preview',len(rows),w,h,tmp);parts.extend(filters)
            parts.append(f"[before][{label}]hstack,select='eq(n,{mid-lo})'[out]")
            graph=tmp/'preview.txt';graph.write_text(';'.join(parts),encoding='utf-8')
            try:raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin',*args,*extra,'-filter_complex_threads','1',*edit.graph_file_args(str(graph)),'-map','[out]','-frames:v','1','-threads','1','-c:v','mjpeg','-q:v','3','-f','image2pipe','-'],timeout=25)
            except (OSError,subprocess.SubprocessError) as exc:raise ValueError('Optical preview render failed') from exc
        if not raw.startswith(b'\xff\xd8') or len(raw)>1_500_000 or any(stamp(v[0])!=v for v in versions):raise ValueError('Invalid or changed preview media')
        return raw,mid
    finally:SLOTS.release()
