"""Project-local reviewed documentary sources. No network or automatic license clearance."""
from pathlib import Path
from urllib.parse import urlsplit
from functools import lru_cache
import hashlib,json,math,os,re,shutil,tempfile,uuid
import studio_sequence as seq
import studio_timeline as tl

MAX_CLIPS=12
MAX_BYTES=150*1024*1024
EXTENSIONS={'.mp4','.mov','.mkv','.webm','.m4v'}
LICENSES={'owned','permission','CC0 1.0','CC BY 4.0','Pexels License'}
ID=re.compile(r'footage-[a-f0-9]{16}')


def text(value,limit,required=True):
    if not isinstance(value,str) or len(value)>limit or any(ord(c)<32 for c in value):
        raise ValueError('Invalid footage credit or description')
    value=value.strip()
    if required and not value:raise ValueError('Complete the footage credits')
    return value


def metadata(data):
    if not isinstance(data,dict) or set(data)!={'title','creator','license','source_url','keywords','start','end','confirmed','context'}:
        raise ValueError('Invalid footage metadata')
    if data['confirmed'] is not True:raise ValueError('Confirm that you reviewed the footage rights')
    license=data['license']
    if license not in LICENSES:raise ValueError('Select a reviewed footage license')
    url=text(data['source_url'],600,license not in ('owned','permission'))
    if url:
        u=urlsplit(url)
        if u.scheme!='https' or not u.hostname or u.username or u.password or any(c.isspace() for c in url):raise ValueError('Use a public HTTPS source URL')
    keywords=data['keywords']
    if not isinstance(keywords,list) or not 1<=len(keywords)<=16:raise ValueError('Supply up to 16 descriptive footage tags')
    keywords=list(dict.fromkeys(text(x,50).casefold() for x in keywords))
    a,b=data['start'],data['end']
    if any(type(x) not in (float,int) or not math.isfinite(x) or not 0<=x<=1800 for x in (a,b)) or (b and b<=a):raise ValueError('Invalid reviewed source range')
    return {'title':text(data['title'],100),'creator':text(data['creator'],100),'license':license,'source_url':url,'keywords':keywords,'start':float(a),'end':float(b),'confirmed':True,'context':text(data['context'],200)}


def folder(root):
    root=Path(root).resolve(strict=True);f=root/'sequence-footage'
    if f.is_symlink() or (f.exists() and (not f.is_dir() or f.resolve().parent!=root)):raise ValueError('Invalid footage directory')
    return f


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


@lru_cache(maxsize=64)
def checked_digest(path,size,mtime,ctime):return digest(path)


def import_clip(root,stream,filename,data,probe_media):
    data=metadata(data);ext=Path(filename).suffix.lower()
    if ext not in EXTENSIONS:raise ValueError('Choose a supported moving video file')
    with seq.LOCK:
        parent=folder(root);parent.mkdir(exist_ok=True)
        if sum(1 for f in parent.iterdir() if ID.fullmatch(f.name))>=MAX_CLIPS:raise ValueError('At most 12 reviewed project footage clips')
        ident='footage-'+uuid.uuid4().hex[:16]
        tmp=Path(tempfile.mkdtemp(prefix='.staged-',dir=parent));path=tmp/('media'+ext)
        try:
            size=0;h=hashlib.sha256()
            with path.open('xb') as dest:
                while block:=stream.read(1024*1024):
                    size+=len(block)
                    if size>MAX_BYTES:raise ValueError('Footage exceeds 150 MiB')
                    dest.write(block);h.update(block)
                dest.flush();os.fsync(dest.fileno())
            info=probe_media(path);duration=float(info['duration'])
            if not size or not info.get('has_video') or not math.isfinite(duration) or not 1<=duration<=1800:raise ValueError('Choose readable moving footage between one second and 30 minutes')
            if data['end']>duration+.001:raise ValueError('Reviewed source range exceeds the actual clip')
            lo=math.ceil(data['start']*30-1e-8);hi=min(tl.duration_frames(duration),math.floor((data['end'] or duration)*30+1e-8))
            if hi-lo<30:raise ValueError('Reviewed range must contain at least one second')
            record={'schema':1,'id':ident,'file':path.name,'size':size,'sha256':h.hexdigest(),'duration':duration,'approved_range':[lo,hi],'credit':data}
            with (tmp/'manifest.json').open('x',encoding='utf-8') as f:json.dump(record,f,ensure_ascii=False,allow_nan=False);f.flush();os.fsync(f.fileno())
            os.rename(tmp,parent/ident)
            return {'id':ident,'duration':duration,'approved_range':[lo,hi],'credit':data}
        finally:
            if tmp.exists():shutil.rmtree(tmp)


def assets(root):
    parent=folder(root);out={}
    if not parent.exists():return out
    for f in sorted(parent.iterdir())[:64]:
        if not ID.fullmatch(f.name) or not f.is_dir() or f.is_symlink():continue
        try:
            m=f/'manifest.json'
            if m.is_symlink() or m.stat().st_size>8192:continue
            r=json.loads(m.read_text(encoding='utf-8'))
            if r['schema']!=1 or r['id']!=f.name or r['file'] not in {'media'+ext for ext in EXTENSIONS}:continue
            p=f/r['file'];s=p.stat()
            if not p.is_file() or p.is_symlink() or s.st_size!=r['size'] or not 0<s.st_size<=MAX_BYTES:continue
            if checked_digest(str(p.resolve()),s.st_size,s.st_mtime_ns,s.st_ctime_ns)!=r['sha256']:continue
            c=metadata(r['credit']);duration=float(r['duration']);lo,hi=r['approved_range']
            if not math.isfinite(duration) or not 1<=duration<=1800 or type(lo)!=int or type(hi)!=int or not 0<=lo<hi<=tl.duration_frames(duration) or hi-lo<30:continue
            if lo!=math.ceil(c['start']*30-1e-8) or hi!=min(tl.duration_frames(duration),math.floor((c['end'] or duration)*30+1e-8)):continue
            out[f.name]={'path':p,'duration':duration,'has_video':True,'has_audio':False,'music':False,'keywords':c['keywords'],'approved_range':[lo,hi],'credit':c,'sha256':r['sha256']}
            if len(out)>=MAX_CLIPS:break
        except (ValueError,OSError,KeyError,TypeError,OverflowError):continue
    return out


@lru_cache(maxsize=64)
def _scan(path,size,mtime,lo,hi,n):
    from studio_sequence_shot_scan import _features
    import subprocess
    end=hi-n
    if end<lo:return ()
    starts=sorted({lo+round((end-lo)*frac/15)*15 for frac in (0.,.32,.65,1.)}|{end})
    rows=[]
    for start in starts:
        if not lo<=start<=end:continue
        try:rows.extend((q,off) for q,off in _features(path,start,n,hi/30) if lo<=off and off+n<=hi)
        except (OSError,ValueError,subprocess.TimeoutExpired):continue
    selected=[]
    for q,off in sorted(set(rows),key=lambda x:(-x[0],x[1])):
        if all(abs(off-other)>=max(n,150) for _,other in selected):selected.append((q,off))
        if len(selected)>=2:break
    return tuple(selected)


def windows(asset,n):
    lo,hi=asset['approved_range'];p=Path(asset['path']);s=p.stat()
    return _scan(str(p.resolve()),s.st_size,s.st_mtime_ns,lo,hi,n)


def propose(state,all_assets,words,instruction):
    from studio_sequence_film_schedule import protected_intervals,schedule,terms
    seq.validate(state,all_assets);total=state['base']['frames'];spoken=tl.remap_words(words,state['base'])
    def empty(warning):return {'suggestions':[],'warning':warning}
    if not spoken:return empty('Documentary selection needs an aligned transcript.')
    candidates=[];budget=min(6,seq.MAX_LAYERS-len(state['layers']))
    if budget<=0:return empty('No available picture layer slots.')
    for key,a in sorted(all_assets.items()):
        if 'credit' not in a or not a.get('approved_range'):continue
        lo,hi=a['approved_range'];n=min(60 if terms(instruction)&{'fast','energetic','punchy'} else 90,hi-lo)
        if n<30:continue
        options=windows(a,n)
        if options:
            quality,off=options[0];tags=terms(' '.join(a['keywords']))
            candidates.append((key,n,(quality,off,quality,0.),tags))
    chosen=schedule(candidates,spoken,total,protected_intervals(state,spoken),budget)
    if not chosen:return empty('No reviewed footage matched an unprotected narration cue; original edit unchanged.')
    ids={x['id'] for x in state['layers']};actions=[];proof=[]
    for score,key,n,at,off,q,m,tags in chosen:
        ident=next('doc-'+str(i) for i in range(1,1000) if 'doc-'+str(i) not in ids);ids.add(ident)
        actions.append({'op':'put','layer':{'id':ident,'kind':'visual','asset':key,'at':at,'length':n,'offset':off,'fade':3}})
        proof.append({'asset':key,'at_seconds':at/30,'offset_seconds':off/30,'matching_tags':tags,'quality':q,'credit':all_assets[key]['credit']})
    action={'op':'batch','actions':actions};c=seq.apply(state,action,all_assets)
    return {'suggestions':[{'reason':'Compose reviewed documentary footage using decoded shot quality, source-range limits and matching narration tags.','action':action,'preview':{'before_frames':total,'after_frames':c['base']['frames'],'layers':c['layers'],'transitions':c['transitions']},'evidence':proof}],'warning':'Owner-reviewed credits and tags, not automatic legal clearance or verified historical identity. Review the proposed illustrative footage before applying.'}


def credits(state,all_assets):
    out=[];pos=0
    def add(key,at,offset,length,kind):
        a=all_assets[key]
        if 'credit' in a:out.append({'asset':key,'timeline_start_frame':at,'source_start_frame':offset,'length_frames':length,'track':kind,'credit':a['credit'],'source_sha256':a['sha256']})
    for p in state['base']['pieces']:
        add(p['asset'],pos,p['start'],p['length'],'base');pos+=p['length']
    for x in state['layers']:
        if x['kind']=='visual':add(x['asset'],x['at'],x['offset'],x['length'],'cutaway')
    return {'schema':1,'fps':30,'scope':'Owner-reviewed source credits; not independent license verification.','footage':out}
