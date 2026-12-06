"""Bounded, local, persistent scouting of long footage for a storyboard shot.

Owner tags support lexical retrieval; image quality is measured, not semantic.
Never select or change the timeline during a scout. The board re-reviews takes.
"""
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess
import time

import studio_cinematic_board as board
from studio_sequence_shot_scan import _features

MAX_REGIONS=24
MAX_ASSETS=6
MAX_CACHE=2048
VERSION=1


def tokens(text):
    return set(re.findall(r'[^\W_]+',text.casefold()))


def region_starts(lo,hi,n,count):
    last=hi-n
    if last<lo:return []
    if count==1 or last==lo:return [lo]
    return sorted({min(last,lo+round((last-lo)*i/(count-1)/15)*15) for i in range(count)})


class Cache:
    def __init__(self,root):
        self.path=Path(root)/'production-scout-v1.sqlite3'
        if self.path.is_symlink() or (self.path.exists() and (not self.path.is_file() or self.path.stat().st_size>32*1024*1024)):raise ValueError('Invalid scout cache')
        with self.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS evidence (key TEXT PRIMARY KEY, rows TEXT NOT NULL, touched REAL NOT NULL)')
    @contextmanager
    def connection(self):
        db=sqlite3.connect(self.path,timeout=5)
        try:
            with db:yield db
        finally:db.close()
    def get(self,key):
        with self.connection() as db:
            hit=db.execute('SELECT rows FROM evidence WHERE key=?',(key,)).fetchone()
            if hit:db.execute('UPDATE evidence SET touched=? WHERE key=?',(time.time(),key))
        return json.loads(hit[0]) if hit else None
    def put(self,key,rows):
        with self.connection() as db:
            db.execute('INSERT OR REPLACE INTO evidence VALUES (?,?,?)',(key,json.dumps(rows,allow_nan=False),time.time()))
            db.execute('DELETE FROM evidence WHERE key IN (SELECT key FROM evidence ORDER BY touched DESC,key LIMIT -1 OFFSET ?)',(MAX_CACHE,))


def ranges(saved,state,shot_id,assets):
    blocked={}
    def reserve(key,start,n):
        if key in assets:
            p=str(Path(assets[key]['path']).resolve());blocked.setdefault(p,[]).append((start,start+n))
    for shot in saved['shots']:
        for take in shot['takes']:
            if shot['id']==shot_id or take['id']==shot['selected']:
                reserve(take['asset'],take['offset'],take['length'])
    for piece in state['base']['pieces']:
        if piece['asset']!='source':reserve(piece['asset'],piece['start'],piece['length'])
    for layer in state['layers']:
        if layer['kind']=='visual':reserve(layer['asset'],layer['offset'],layer['length'])
    return blocked


def scout(root,saved,state,assets,shot_id,query='',*,cancel=lambda:None,progress=lambda n:None,scan=_features):
    if not isinstance(query,str) or len(query)>160:raise ValueError('Scout query exceeds budget')
    review=board.review(saved,state,assets)
    if review['issues']:raise ValueError('; '.join(review['issues']))
    shot=board.shot_by_id(saved,shot_id);n=shot['end']-shot['start']
    if not 24<=n<=180 or len(shot['takes'])>=8:raise ValueError('Choose a 0.8–6 second shot with an available take slot')
    words=tokens(query);refs={r['asset'] for r in saved['references'] if r['id'] in shot['references']}
    blocked=ranges(saved,state,shot_id,assets);eligible=[];paths=set()
    for key,a in sorted(assets.items()):
        if key=='source' or not a.get('has_video') or a.get('music') or a.get('scene_direction') or a.get('blender_take') or a.get('comfy_take'):continue
        tags=tokens(' '.join([key,*map(str,a.get('keywords',[]))]));matches=sorted(words&tags)
        if words and not words<=tags:continue
        try:
            length=math.floor(float(a['duration'])*30+1e-7);lo,hi=a.get('approved_range',(0,length))
            if hi-lo<n or not 0<=lo<hi<=length:continue
            version=board.asset_version(assets,key,lo,n);p=str(Path(a['path']).resolve())
        except (OSError,ValueError,KeyError,TypeError):continue
        eligible.append((key,p,version,lo,hi,matches,key in refs))
    eligible.sort(key=lambda x:(not x[6],x[0]));unique=[]
    for row in eligible:
        if row[1] not in paths:unique.append(row);paths.add(row[1])
    eligible=unique[:MAX_ASSETS];cache=Cache(root);work=[]
    if eligible:
        per=MAX_REGIONS//len(eligible)
        for row in eligible:
            for start in region_starts(row[3],row[4],n,per):work.append((row,start))
    candidates=[];hits=0;failed=0;decoded=0
    for i,(row,start) in enumerate(work):
        cancel();key,path,version,lo,hi,matches,ref=row
        st=Path(path).stat();ck=hashlib.sha256(json.dumps([VERSION,version,st.st_ctime_ns,st.st_ino,start,n,hi]).encode()).hexdigest()
        rows=cache.get(ck)
        if rows is None:
            try:rows=scan(path,start,n,hi/30)
            except (OSError,subprocess.SubprocessError,ValueError):failed+=1;progress(round(95*(i+1)/len(work)));continue
            if board.asset_version(assets,key,start,n)!=version:raise ValueError('Scout media changed during decode')
            cache.put(ck,rows);decoded+=1
        else:hits+=1
        if board.asset_version(assets,key,start,n)!=version:raise ValueError('Scout media changed')
        for q,off in rows:
            if type(off) is not int or type(q) not in (int,float) or not math.isfinite(q) or not .35<=q<=1 or not lo<=off<=hi-n:continue
            if any(off<b and off+n>a for a,b in blocked.get(path,[])):continue
            candidates.append({'asset':key,'offset':off,'length':n,'quality':q,'version':version,'tag_matches':matches,'reference_source':ref})
        progress(round(95*(i+1)/len(work)))
    # Prefer a reference source when present; diversify first by source, then by time.
    selected=[];seen=set();ranked=sorted(candidates,key=lambda c:(not c['reference_source'],-c['quality'],c['asset'],c['offset']))
    for diverse in (True,False):
        for c in ranked:
            if len(selected)>=4:break
            if diverse and c['asset'] in seen:continue
            if any(c['asset']==x['asset'] and abs(c['offset']-x['offset'])<max(n,90) for x in selected):continue
            selected.append(c);seen.add(c['asset'])
    for c in selected:
        if board.asset_version(assets,c['asset'],c['offset'],n)!=c['version']:raise ValueError('Scout media changed before review')
    cancel();progress(100)
    return {'shot':shot_id,'candidates':selected,'regions':len(work),'cache_hits':hits,'decoded':decoded,'failed':failed,'assets_scanned':len(eligible),'assets_eligible':len(unique),'notice':'Sparse measured picture windows and owner tags; reference-source preference is not identity verification. Explicit registration rechecks the media.'}
