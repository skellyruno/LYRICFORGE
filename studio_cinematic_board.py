"""Persistent production board, independent of the saved sequence schema.

All clocks are integer 30fps frames. References are owner-authored, never
inferred identity. Media versions are stat fingerprints, not content hashes.
"""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
from studio_atomic_publish import publish_staged

LOCK=threading.RLock()
LIMIT=2_000_000


class Conflict(ValueError):
    pass


def integer(v,lo,hi):
    if type(v) is not int or not lo<=v<=hi:raise ValueError('Invalid production frame or revision')
    return v


def label(v,limit=160):
    if not isinstance(v,str) or not 0<len(v.strip())<=limit or any(ord(c)<32 for c in v):raise ValueError('Invalid production label')
    return v.strip()


def asset_version(assets,key,offset,length):
    if not isinstance(key,str) or key not in assets:raise ValueError('Unknown production asset')
    a=assets[key]
    if not a.get('has_video'):raise ValueError('Production reference needs picture media')
    n=math.floor(float(a['duration'])*30+1e-7)
    integer(offset,0,n-1);integer(length,1,n-offset)
    lo,hi=a.get('approved_range',(0,n))
    if offset<lo or offset+length>hi:raise ValueError('Outside reviewed source range')
    p=Path(a['path'])
    if p.is_symlink() or not p.is_file():raise ValueError('Unavailable production media')
    st=p.stat()
    return hashlib.sha256(json.dumps([str(p.resolve()),st.st_size,st.st_mtime_ns]).encode()).hexdigest()


def soundtrack(state,assets,ident):
    rows=[x for x in state['layers'] if x['id']==ident and x['kind'] in ('music','stem') and x['gain']>0]
    if len(rows)!=1:raise ValueError('Choose a saved audible soundtrack')
    x=rows[0];a=assets[x['asset']];p=Path(a['path'])
    if not p.is_file() or p.is_symlink():raise ValueError('Unavailable soundtrack')
    st=p.stat();version=hashlib.sha256(json.dumps([str(p.resolve()),st.st_size,st.st_mtime_ns]).encode()).hexdigest()
    return {**{k:x[k] for k in ('id','asset','at','offset','length','gain','fade_in','fade_out','duck')},'version':version}


def new_board():
    return {'schema':1,'revision':0,'concept':'','soundtrack':None,'style':None,'shots':[],'references':[]}


def shot_by_id(board,ident):
    integer(ident,1,1000)
    s=next((s for s in board['shots'] if s['id']==ident),None)
    if s is None:raise ValueError('Unknown production shot')
    return s


def save_plan(board,command,state,assets):
    track=soundtrack(state,assets,command['layer']);style=command['style']
    if style not in ('narrative','performance','abstract','analog_ritual'):raise ValueError('Invalid production style')
    rows=command['shots']
    if not isinstance(rows,list) or not 1<=len(rows)<=1000:raise ValueError('Invalid shot list')
    result=[];cursor=0
    for i,s in enumerate(rows,1):
        if not isinstance(s,dict) or set(s)!={'start','end','framing','motion'}:raise ValueError('Invalid shot fields')
        start=integer(s['start'],0,track['length']-1);end=integer(s['end'],start+1,track['length'])
        if start!=cursor or s['framing'] not in ('wide','medium','close','detail') or s['motion'] not in ('restrained','flow','accent'):raise ValueError('Shots must cover the soundtrack without gaps')
        result.append(dict(id=i,**s,references=[],takes=[],selected=None));cursor=end
    if cursor!=track['length']:raise ValueError('Shot list does not cover soundtrack')
    old=board['shots']
    authored=any(s['references'] or s['takes'] for s in old)
    if authored:
        # Never discard manual continuity decisions or retime selected media implicitly.
        if board['soundtrack']!=track or [(s['start'],s['end']) for s in old]!=[(s['start'],s['end']) for s in result]:raise ValueError('Storyboard contains authored assignments; preserve it before replanning')
        for a,b in zip(result,old):
            for k in ('references','takes','selected'):a[k]=copy.deepcopy(b[k])
    board.update(soundtrack=track,style=style,shots=result)


def assess(assets,key,offset,length):
    from studio_sequence_shot_scan import _features
    a=assets[key];p=Path(a['path']).resolve();hi=a.get('approved_range',(0,math.floor(a['duration']*30)))[1]
    before=asset_version(assets,key,offset,length)
    if any(a.get(provider+'_take') for provider in ('blender','comfy','talkinghead','emblem')):
        from studio_generated_quality import assess as generated_assess
        score=generated_assess(p,offset,length)
    else:
        rows=_features(str(p),offset,length,min(a['duration'],hi/30))
        score=next((float(q) for q,at in rows if at==offset),None)
    if before!=asset_version(assets,key,offset,length):raise ValueError('Media changed during review')
    return score


def review(board,state,assets,*,direction=False):
    issues=[]
    if board['soundtrack']:
        try:current=soundtrack(state,assets,board['soundtrack']['id'])
        except (ValueError,KeyError,OSError):current=None
        if current!=board['soundtrack']:issues.append('Soundtrack changed; shot timing needs review')
    def stale(row):
        try:return asset_version(assets,row['asset'],row['offset'],row['length'])!=row['version']
        except (ValueError,KeyError,OSError):return True
    stale_refs=[r['id'] for r in board['references'] if stale(r)]
    if stale_refs:issues.append('Reference media changed or missing')
    stale_takes=[]
    for s in board['shots']:
        for t in s['takes']:
            if stale(t):stale_takes.append([s['id'],t['id']])
    if stale_takes:issues.append('Take media changed or missing')
    result={'issues':issues,'stale_references':stale_refs,'stale_takes':stale_takes,
            'shot_count':len(board['shots']),'selected_count':sum(s['selected'] is not None for s in board['shots'])}
    if direction:
        from studio_production_campaign import campaign
        result['direction']=campaign(board,state,assets,result)
    return result


def mutate(board,command,state,assets,scanner=assess):
    b=copy.deepcopy(board);op=command.get('op')
    if op=='save_plan':save_plan(b,command,state,assets)
    elif op=='concept':
        text=command['text']
        if not isinstance(text,str) or len(text)>1000 or any(ord(c)<32 and c not in '\n\t' for c in text):raise ValueError('Invalid creative concept')
        b['concept']=text.strip()
    elif op=='reference':
        ident=label(command['id'],40);kind=command['kind']
        if not re.fullmatch('[a-z0-9_-]{1,40}',ident) or kind not in ('character','location','look','prop'):raise ValueError('Invalid reference identity or kind')
        if any(r['id']==ident for r in b['references']):raise ValueError('Reference IDs are immutable; use a new ID')
        if len(b['references'])>=64:raise ValueError('Reference budget exceeded')
        key=command['asset'];at=command['frame'];v=asset_version(assets,key,at,1)
        b['references'].append(dict(id=ident,kind=kind,name=label(command['name']),asset=key,offset=at,length=1,version=v))
    elif op=='assign':
        s=shot_by_id(b,command['shot']);refs=command['references']
        if not isinstance(refs,list) or len(refs)>12 or any(not isinstance(x,str) for x in refs) or len(set(refs))!=len(refs) or not set(refs)<={r['id'] for r in b['references']}:raise ValueError('Invalid shot reference assignments')
        s['references']=list(refs)
    elif op=='take':
        s=shot_by_id(b,command['shot']);n=s['end']-s['start'];key=command['asset'];off=command['offset']
        if not 24<=n<=180:raise ValueError('Take comparison supports 0.8–6 second shots')
        if len(s['takes'])>=8:raise ValueError('Maximum eight takes per shot')
        if any(t['asset']==key and t['offset']==off for t in s['takes']):raise ValueError('Take already registered')
        v=asset_version(assets,key,off,n)
        if 'expected_version' in command:
            if command['expected_version']!=v:raise ValueError('Scout media changed; review it again')
            from studio_cinematic_scout import ranges
            path=str(Path(assets[key]['path']).resolve())
            if any(off<hi and off+n>lo for lo,hi in ranges(b,state,s['id'],assets).get(path,[])):raise ValueError('Scout range conflicts with a used take or picture edit')
        if assets[key].get('scene_direction'):raise ValueError('Place music-directed scene takes using the Scene Stage timing guard')
        q=scanner(assets,key,off,n)
        if q is not None and (type(q) not in (int,float) or not math.isfinite(q) or not 0<=q<=1):raise ValueError('Invalid measured quality')
        if v!=asset_version(assets,key,off,n):raise ValueError('Media changed during take review')
        s['takes'].append(dict(id=len(s['takes'])+1,asset=key,offset=off,length=n,version=v,quality=q))
    elif op=='accept_suggestions':
        from studio_production_selection import accept_suggestions
        r=review(b,state,assets,direction=True)
        if r['issues']:raise ValueError('; '.join(r['issues']))
        for shot_id,take_id in accept_suggestions(b['shots'],r['direction'],command.get('suggestions')):
            shot_by_id(b,shot_id)['selected']=take_id
    elif op=='select':
        s=shot_by_id(b,command['shot']);ident=integer(command['take'],1,8)
        t=next((t for t in s['takes'] if t['id']==ident),None)
        if t is None or t['quality'] is None or asset_version(assets,t['asset'],t['offset'],t['length'])!=t['version']:raise ValueError('Take is unreviewed or stale')
        s['selected']=ident
    else:raise ValueError('Unknown production command')
    b['revision']+=1
    return b


def prepare(board,state,assets,shots):
    """Review-only action; caller must run existing seq.apply and revision gate."""
    if not isinstance(shots,list) or not 1<=len(shots)<=6 or any(type(i) is not int for i in shots) or len(set(shots))!=len(shots):raise ValueError('Choose one to six distinct shots')
    r=review(board,state,assets)
    if r['issues']:raise ValueError('; '.join(r['issues']))
    if not board['soundtrack']:raise ValueError('Save a storyboard first')
    occupied=[(x['at'],x['at']+x['length']) for x in state['layers'] if x['kind'] not in ('music','stem','sfx')]
    occupied.extend((t['at']-t['half'],t['at']+t['half']) for t in state['transitions'])
    ids={x['id'] for x in state['layers']};actions=[]
    if len(state['layers'])+len(shots)>12:raise ValueError('No available layer slots')
    for ident in sorted(shots):
        s=shot_by_id(board,ident);t=next((x for x in s['takes'] if x['id']==s['selected']),None)
        if t is None or t['quality'] is None:raise ValueError('Select a measured take first')
        at=board['soundtrack']['at']+s['start'];end=at+t['length']
        if end>state['base']['frames'] or any(at<b and end>a for a,b in occupied):raise ValueError('Selected shot overlaps protected picture or transition')
        key=f'board-shot-{ident}'
        if key in ids:raise ValueError('Selected shot already placed')
        occupied.append((at,end));ids.add(key)
        actions.append({'op':'put','layer':{'id':key,'kind':'visual','asset':t['asset'],'at':at,'length':t['length'],'offset':t['offset'],'fade':0}})
    return {'op':'batch','actions':actions}


def assembly_action(board,state,assets,shots,max_pieces=96):
    if not isinstance(shots,list) or not 1<=len(shots)<=max_pieces or any(type(i) is not int for i in shots) or len(set(shots))!=len(shots):raise ValueError('Choose distinct shots within the base piece budget')
    r=review(board,state,assets)
    if r['issues']:raise ValueError('; '.join(r['issues']))
    if not board['soundtrack']:raise ValueError('Save a storyboard first')
    edits=[]
    for ident in sorted(shots):
        s=shot_by_id(board,ident);t=next((t for t in s['takes'] if t['id']==s['selected']),None)
        if t is None or t['quality'] is None:raise ValueError('Select a measured take first')
        edits.append({'asset':t['asset'],'at':board['soundtrack']['at']+s['start'],'length':t['length'],'offset':t['offset']})
    return {'op':'assemble-picture','edits':edits}


class Store:
    def __init__(self,root):self.path=Path(root)/'production-board-v1.json'
    def get(self):
        with LOCK:
            if self.path.is_symlink():raise ValueError('Invalid production storage')
            if not self.path.exists():return new_board()
            if self.path.stat().st_size>LIMIT:raise ValueError('Production board exceeds storage budget')
            b=json.loads(self.path.read_text(encoding='utf-8'))
            if b.get('schema')!=1:raise ValueError('Unsupported production board schema')
            return b
    def snapshot(self,revision):
        b=self.get()
        if type(revision) is not int or revision!=b['revision']:raise Conflict('Production board changed; reload it')
        return b
    def _write(self,b,target,*,exclusive=False):
        data=json.dumps(b,ensure_ascii=False,allow_nan=False).encode()
        if len(data)>LIMIT:raise ValueError('Production board exceeds storage budget')
        fd,tmp=tempfile.mkstemp(prefix='.production-',dir=self.path.parent)
        try:
            with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
            if exclusive:publish_staged(tmp,target)
            else:os.replace(tmp,target)
        finally:Path(tmp).unlink(missing_ok=True)
    def archive(self,revision,*,guard=lambda:None):
        with LOCK:
            b=self.snapshot(revision);guard()
            if not b['shots'] and not b['references'] and not b['concept']:raise ValueError('No authored board to archive')
            target=self.path.parent/f'production-board-archive-{revision}.json'
            if target.exists() or target.is_symlink():raise ValueError('Archive already exists; current board preserved')
            if len(list(self.path.parent.glob('production-board-archive-*.json')))>=32:raise ValueError('Archive budget reached; export existing boards first')
            self._write(b,target,exclusive=True)
            fresh=new_board();fresh['revision']=revision+1
            self._write(fresh,self.path)
            return fresh
    def edit(self,revision,command,state,assets,*,scanner=assess,guard=lambda:None):
        # Expensive media review happens outside the lock; compare-and-swap on publication.
        b=mutate(self.snapshot(revision),command,state,assets,scanner)
        with LOCK:
            self.snapshot(revision);guard();self._write(b,self.path)
        return b
