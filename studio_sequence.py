"""Versioned, non-destructive sequence and independent visual/audio layers.
Frame units throughout; server asset identifiers only. No user paths or filters.
"""
from __future__ import annotations
import copy, json, math, os, re, tempfile, threading
from pathlib import Path
import studio_timeline as tl
import studio_tracked_graphic as tracked
import studio_mv_live_participant as live
import studio_mv_live_editorial as editorial
import studio_cinematic_layers as cine
import studio_cinematic_effects as effects
import studio_analog_ritual as analog

SCHEMA=1
HISTORY=24
STORE_LIMIT=4_000_000
MAX_SOURCE_FRAMES=24*60*60*30
MAX_LAYERS=12
LOCK=threading.RLock()
SFX={'pop','whoosh','riser','impact'}

def integer(n,lo,hi):
    if type(n) is not int or not lo<=n<=hi: raise ValueError(f'Expected integer between {lo} and {hi}')
    return n

def gain(n):
    if type(n) not in (int,float) or not math.isfinite(n) or not 0<=n<=1: raise ValueError('Gain must be 0–1')
    return float(n)

def version(asset):
    p=Path(asset['path'])
    if not p.is_file() or p.is_symlink():raise ValueError('Missing or invalid media')
    try:s=p.stat()
    except OSError as exc:raise ValueError('Missing or invalid media') from exc
    return [str(p.resolve()),s.st_size,s.st_mtime_ns]

def initial(assets):
    base=tl.plan({'source':assets['source']},'keep original')
    return {'base':base,'layers':[],'transitions':[],'media':{'source':version(assets['source'])}}

def used(state):
    return {x for p in state['base']['pieces'] for x in (p['asset'],p['audio']) if x} | {x['asset'] for x in state['layers'] if x['kind'] not in ('sfx','tracked','editorial','title')}

def validate(state,assets,*,check_versions=True):
    base=state['base']; total=integer(base['frames'],1,tl.MAX_FRAMES)
    if 'analog_ritual' in state:analog.validate(state['analog_ritual'],total)
    if base['fps']!=tl.FPS or len(base['pieces'])>tl.MAX_PIECES or sum(p['length'] for p in base['pieces'])!=total:raise ValueError('Invalid base clock')
    if len(state['layers'])>MAX_LAYERS or len(state['transitions'])>32:raise ValueError('Too many layers or transitions')
    def bounds(asset,start,n,kind):
        if asset not in assets or not assets[asset].get(kind):raise ValueError(f'Missing or incompatible asset: {asset}')
        # Timeline length and source seek range are independent clocks.
        integer(n,1,tl.MAX_FRAMES)
        source_frames=min(MAX_SOURCE_FRAMES,tl.duration_frames(assets[asset]['duration']))
        integer(start,0,source_frames-1)
        if start+n>source_frames:raise ValueError('Media range exceeds available footage or 24-hour source budget')
        if 'approved_range' in assets[asset]:
            lo,hi=assets[asset]['approved_range']
            if start<lo or start+n>hi:raise ValueError('Media range exceeds reviewed footage interval')
    for p in base['pieces']:
        bounds(p['asset'],p['start'],p['length'],'has_video')
        if p['audio']:bounds(p['audio'],p['audio_start'],p['length'],'has_audio')
    ids=set()
    for x in state['layers']:
        if not re.fullmatch('[a-z0-9_-]{1,40}',x['id']) or x['id'] in ids:raise ValueError('Invalid or duplicate layer ID')
        ids.add(x['id']); start=integer(x['at'],0,total-1);n=integer(x['length'],1,total-start)
        if x['kind']=='visual':
            bounds(x['asset'],x['offset'],n,'has_video');integer(x['fade'],0,n//2)
            fi=integer(x.get('fade_in',x['fade']),0,n);integer(x.get('fade_out',x['fade']),0,n-fi)
            if 'camera' in x:cine.camera(x['camera'],tl.duration_frames(assets[x['asset']]['duration']))
            if 'effects' in x:
                effects.validate(x['effects'],tl.duration_frames(assets[x['asset']]['duration']))
                if n>effects.MAX_EFFECT_FRAMES:raise ValueError('Picture finishing is limited to 60 seconds per layer')
        elif x['kind']=='title':
            cine.title(x['title']);fi=integer(x.get('fade_in',0),0,n);integer(x.get('fade_out',0),0,n-fi)
        elif x['kind']=='tracked':
            tracked.validate(state,x)
        elif x['kind']=='participant':
            live.validate(state,x,assets)
        elif x['kind']=='editorial':
            editorial.validate(state,x)
        elif x['kind'] in ('music','stem'):
            bounds(x['asset'],x['offset'],n,'has_audio');gain(x['gain']);integer(x['fade_in'],0,n);integer(x['fade_out'],0,n-x['fade_in'])
            if type(x['duck']) is not bool or (x['kind']=='stem' and x['duck']):raise ValueError('Invalid duck setting')
        elif x['kind']=='sfx':
            if x['effect'] not in SFX:raise ValueError('Unsupported effect')
            gain(x['gain']);integer(x.get('offset',0),0,tl.MAX_FRAMES-n)
        else:raise ValueError('Unknown track kind')
    if sum(x['length'] for x in state['layers'] if x['kind']=='visual' and 'effects' in x)>3600:raise ValueError('Picture finishing budget: 120 combined seconds')
    participants=[x for x in state['layers'] if x['kind']=='participant']
    if len(participants)>4 or sum(x['length'] for x in participants)>720:raise ValueError('Live participant budget: four layers and 24 combined seconds')
    editorial_layers=[x for x in state['layers'] if x['kind']=='editorial']
    legacy=[x for x in editorial_layers if x.get('mode') not in editorial.MODES];new=[x for x in editorial_layers if x.get('mode') in editorial.MODES]
    if len(editorial_layers)>6 or len(legacy)>4 or sum(x['length'] for x in legacy)>720 or sum(x['length'] for x in new)>3600:raise ValueError('Editorial budget: six layers, 24 legacy and 120 new-direction seconds')
    tracks=[x for x in state['layers'] if x['kind']=='tracked']
    if len(tracks)>8 or sum(x['length'] for x in tracks)>1800:raise ValueError('Tracking budget: eight graphics and 60 combined seconds per sequence')
    # One music bed at any instant; multiple independently editable clips allowed.
    music=sorted((x['at'],x['at']+x['length']) for x in state['layers'] if x['kind']=='music')
    if any(a[1]>b[0] for a,b in zip(music,music[1:])):raise ValueError('Music clips must not overlap')
    cursor=0; boundaries={}
    pieces=base['pieces']
    for i,p in enumerate(pieces[:-1]):
        cursor+=p['length'];boundaries[cursor]=min(p['length'],pieces[i+1]['length'])//2
    seen=set()
    for t in state['transitions']:
        at=integer(t['at'],1,total-1)
        if at not in boundaries or at in seen or t['kind']!='dip':raise ValueError('Transition must be on a unique base cut')
        integer(t['half'],1,boundaries[at]);seen.add(at)
    if check_versions:
        for k in used(state):
            if k not in assets or state['media'].get(k)!=version(assets[k]):raise ValueError(f'Media changed or missing: {k}; restore it or reset sequence')
    return state

def update_media(state,assets):
    # Existing used assets must have been validated before mutation.
    state['media']={k:version(assets[k]) for k in sorted(used(state))}

def apply(state,action,assets):
    s=copy.deepcopy(state);s.pop('ripple_report',None);kind=action.get('op');total=s['base']['frames']
    if kind in ('ripple','base','assemble-picture','stem-assembly') and 'analog_ritual' in s:raise ValueError('Remove Analog Ritual treatment before changing the timeline clock; re-plan afterward')
    if kind=='analog-ritual':
        if action.get('treatment') is None:s.pop('analog_ritual',None)
        else:s['analog_ritual']=analog.validate(action['treatment'],total)
    elif kind=='batch':
        actions=action.get('actions')
        if not isinstance(actions,list) or not 1<=len(actions)<=6 or any(not isinstance(x,dict) or x.get('op') not in ('ripple','put','transition','analog-ritual') for x in actions):raise ValueError('Invalid sequence batch')
        reports=[]
        for item in actions:
            s=apply(s,item,assets);reports.extend(s.get('ripple_report',[]))
        if reports:s['ripple_report']=reports
    elif kind=='ripple':
        from studio_sequence_ripple import ripple
        s=ripple(s,action['instruction'],assets)
    elif kind in ('assemble-picture','stem-assembly'):
        if kind=='stem-assembly':
            from studio_stem_direction import verify_versions
            verify_versions(assets,action['versions'],action['edits'])
        from studio_cinematic_assembly import assemble
        s['base']=assemble(s['base'],s['layers'],s['transitions'],assets,action['edits'],max_pieces=tl.MAX_PIECES)
    elif kind=='base':
        # Avoid silent movement of separately timed layers. Visual-only replacement
        # can preserve the clock, but rebuilding a base is an explicit operation.
        if s['layers'] or s['transitions']:raise ValueError('Remove independent layers/transitions before rebuilding the base timeline')
        s['base']=tl.plan({k:v for k,v in assets.items() if v.get('has_video')},action['instruction'])
    elif kind=='put':
        x=action['layer']; typ=x['kind']
        common={'id':x['id'],'kind':typ,'at':x['at'],'length':x['length']}
        if typ=='visual':
            row={**common,'asset':x['asset'],'offset':x.get('offset',0),'fade':x.get('fade',0),**{k:x[k] for k in ('fade_in','fade_out') if k in x}}
            if 'camera' in x:row['camera']=cine.camera(x['camera'],tl.duration_frames(assets[x['asset']]['duration']))
            if 'effects' in x:row['effects']=effects.validate(x['effects'],tl.duration_frames(assets[x['asset']]['duration']))
            # Camera keys belong to the source clock, so ripple edits retain them.
        elif typ=='title': row={**common,'title':cine.title(x['title']),'fade_in':x.get('fade_in',0),'fade_out':x.get('fade_out',0)}
        elif typ=='tracked': row={**common,**tracked.config(x)}
        elif typ=='participant': row={**common,**live.config(x)}
        elif typ=='editorial': row={**common,**editorial.config(x)}
        elif typ in ('music','stem'): row={**common,'asset':x['asset'],'offset':x.get('offset',0),'gain':x.get('gain',.15),'fade_in':x.get('fade_in',0),'fade_out':x.get('fade_out',0),'duck':x.get('duck',True) if typ=='music' else False}
        elif typ=='sfx': row={**common,'effect':x['effect'],'gain':x.get('gain',.12),'offset':x.get('offset',0)}
        else:raise ValueError('Unknown track kind')
        found=next((i for i,v in enumerate(s['layers']) if v['id']==row['id']),None)
        if found is None:s['layers'].append(row)
        else:s['layers'][found]=row
    elif kind=='remove':
        old=len(s['layers']);s['layers']=[x for x in s['layers'] if x['id']!=action['id']]
        if len(s['layers'])==old:raise ValueError('Unknown layer')
    elif kind=='transition':
        at=integer(action['at'],1,total-1);s['transitions']=[t for t in s['transitions'] if t['at']!=at]
        if action.get('kind')!='cut':s['transitions'].append({'at':at,'kind':action['kind'],'half':action['half']})
    elif kind=='reset':return initial(assets)
    else:raise ValueError('Unknown sequence action')
    validate(s,assets,check_versions=False);update_media(s,assets);return s

class Store:
    """Atomic JSON commits with optimistic revision checks and bounded undo/redo."""
    def __init__(self,folder,assets):self.path=Path(folder)/'sequence-v3.json';self.assets=assets
    def _load(self):
        if self.path.exists():
            if self.path.is_symlink() or self.path.stat().st_size>STORE_LIMIT:raise ValueError('Invalid sequence storage')
            d=json.loads(self.path.read_text(encoding='utf-8'))
            if d.get('schema')!=SCHEMA:raise ValueError('Unsupported sequence schema')
            return d
        d={'schema':SCHEMA,'revision':0,'state':initial(self.assets),'undo':[],'redo':[]}
        self._write(d)
        return d
    def _write(self,d):
        # Do not publish a project that its own loader will refuse to open.
        # Keep the nearest undo/redo entries, pruning oldest only as required.
        def encode():return json.dumps(d,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')
        payload=encode()
        while len(payload)>STORE_LIMIT:
            history=max(('undo','redo'),key=lambda k:len(d[k]))
            if not d[history]:raise ValueError('Current sequence exceeds storage budget; previous project preserved')
            d[history].pop(0);d['history_limited']=True;payload=encode()
        fd,tmp=tempfile.mkstemp(prefix='.sequence-',dir=self.path.parent)
        try:
            with os.fdopen(fd,'wb') as f:f.write(payload);f.flush();os.fsync(f.fileno())
            os.replace(tmp,self.path)
        finally:Path(tmp).unlink(missing_ok=True)
    def view(self,d):
        # Paths are internal and not exposed to the browser.
        s=copy.deepcopy(d['state']);s.pop('media',None)
        try:validate(d['state'],self.assets);error=''
        except (ValueError,OSError) as e:error=str(e)
        return {'revision':d['revision'],'state':s,'can_undo':bool(d['undo']),'can_redo':bool(d['redo']),'media_error':error,**({'history_limited':True} if d.get('history_limited') else {})}
    def get(self):
        with LOCK:return self.view(self._load())
    def snapshot(self,revision):
        with LOCK:
            d=self._load()
            if d['revision']!=revision:raise Conflict('Sequence changed; refresh')
            return copy.deepcopy(validate(d['state'],self.assets))
    def mutate(self,revision,action):
        with LOCK:
            d=self._load()
            if d['revision']!=revision:raise Conflict('Sequence changed; refresh')
            s=d['state'];op=action.get('op')
            if op in ('undo','redo'):
                other='redo' if op=='undo' else 'undo'
                if not d[op]:raise ValueError('No '+op+' available')
                candidate=d[op][-1];validate(candidate,self.assets)
                d[op].pop();d[other].append(s);d['state']=candidate
            else:
                if op!='reset':validate(s,self.assets)
                d['state']=apply(s,action,self.assets);d['undo']=(d['undo']+[s])[-HISTORY:];d['redo']=[]
            d['revision']+=1
            self._write(d)
            return self.view(d)

class Conflict(ValueError):pass
