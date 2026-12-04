"""Review-first bounded local generation; immutable takes form the resume ledger."""
import hashlib
import json
import threading
from studio_comfy_takes import native_frames

MAX_PIXELS = 600 * 1280 * 720
_lock = threading.Lock()
_active = set()


def claim(project):
    with _lock:
        if project in _active:
            raise ValueError('A production campaign is already running')
        _active.add(project)


def release(project):
    with _lock:
        _active.discard(project)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,
                                     separators=(',',':'),allow_nan=False).encode()).hexdigest()


def plan(board, revision, assets, review, templates, *, direction, seed=0, limit=4,
         budget=MAX_PIXELS, recipe_id=''):
    if not isinstance(direction,str) or not 1<=len(direction.strip())<=600:
        raise ValueError('Provide creative campaign direction')
    if type(seed) is not int or not 0<=seed<=999999999:
        raise ValueError('Invalid seed')
    if type(limit) is not int or not 1<=limit<=6 or type(budget) is not int or not 1<=budget<=MAX_PIXELS:
        raise ValueError('Invalid campaign budget')
    if review['issues']:
        raise ValueError('; '.join(review['issues']))
    if not board['soundtrack'] or not board['shots']:
        raise ValueError('Save a soundtrack plan first')
    recipes=sorted((t for t in templates if not recipe_id or t['id']==recipe_id),key=lambda t:(t['width']*t['height']*t['fps'],t['id']))
    if recipe_id and not recipes:raise ValueError('Requested workflow unavailable')
    refs={r['id']:r for r in board['references']}
    status={r['shot']:r for r in review['direction']['shots']}
    existing={}
    for key,asset in sorted(assets.items()):
        settings=(asset.get('comfy_take') or {}).get('settings') or {}
        if settings.get('campaign_key'):
            existing.setdefault(settings['campaign_key'],key)
    jobs=[];skipped=[];pixels=frames=0
    for shot in board['shots']:
        ident=shot['id'];n=shot['end']-shot['start']
        def skip(reason,**extra):
            skipped.append({'shot':ident,'reason':reason,**extra})
        if shot['selected'] is not None or not status[ident]['can_generate']:
            skip('Preserve selected, suggested, protected or ineligible shot');continue
        assigned=[refs[k] for k in shot['references']]
        compatible=[t for t in recipes if t['references']==len(assigned)]
        if not compatible:
            skip('No workflow accepts all ordered references');continue
        eligible=[]
        for recipe in compatible:
            try:native=native_frames(recipe,n)
            except ValueError:continue
            eligible.append((native*recipe['width']*recipe['height'],recipe['id'],native,recipe))
        if not eligible:
            skip('No compatible native model frame grid');continue
        cost,_,native,recipe=min(eligible,key=lambda x:(x[0],x[1]))
        roles='; '.join(f'{i}: {r["kind"]} {r["name"]}' for i,r in enumerate(assigned,1))
        prompt='\n'.join(x for x in (direction.strip(),board['concept'],
            f'Shot {ident}; framing: {shot["framing"]}; motion: {shot["motion"]}.',
            'Ordered visual references: '+roles if roles else '',
            'Preserve authored appearance and scene continuity.' if roles else '') if x)
        if len(prompt)>1800:
            skip('Combined prompt exceeds workflow budget');continue
        key=digest({'shot':ident,'start':shot['start'],'end':shot['end'],
                    'soundtrack':board['soundtrack'],'prompt':prompt,'recipe':recipe,
                    'references':assigned,'seed':seed})
        if key in existing:
            skip('Matching render exists; review or register it, or change seed for a retake',asset=existing[key]);continue
        if len(jobs)>=limit or frames+n>900 or pixels+cost>budget:
            skip('Deferred by workload limit');continue
        jobs.append({'shot':ident,'frames':n,'native_frames':native,'template':recipe['id'],
                     'template_sha256':recipe['sha256'],'width':recipe['width'],'height':recipe['height'],
                     'references':[r['id'] for r in assigned],
                     'reference_versions':[r['version'] for r in assigned],
                     'prompt':prompt,'seed':int(key[:12],16)%1000000000,'campaign_key':key})
        frames+=n;pixels+=cost
    result={'sequence_revision':revision,'board_revision':board['revision'],'jobs':jobs,
            'skipped':skipped,'frames':frames,'pixel_frames':pixels,
            'notice':'Review takes before selecting. Pixel-frames are a workload proxy, not a VRAM estimate.'}
    result['plan_id']=digest(result)
    return result
