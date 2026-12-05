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


def recoverable(asset, task):
    """Registry validation has already checked the file digest and exact clock.

    Require matching production provenance as well, never just a filename/key.
    """
    take=asset.get('comfy_take') or {};settings=take.get('settings') or {}
    expected={'campaign_key':task['campaign_key'],'template':task['template'],
              'template_sha256':task['template_sha256'],'frames':task['frames'],
              'width':task['width'],'height':task['height'],'seed':task['seed'],
              'prompt_sha256':hashlib.sha256(task['prompt'].encode()).hexdigest()}
    return (asset.get('has_video') is True and take.get('shot')==task['shot']
            and take.get('references')==task['references']
            and all(settings.get(k)==v for k,v in expected.items())
            and settings.get('native_frames',task['native_frames'])==task['native_frames']
            and settings.get('reference_versions',task['reference_versions'])==task['reference_versions'])


def plan(board, revision, assets, review, templates, *, direction, seed=0, limit=4,
         budget=MAX_PIXELS, recipe_id='', creative_profile='standard'):
    if creative_profile not in ('standard','rural_horror'):raise ValueError('Unknown creative campaign profile')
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
    from studio_horror_direction import directions
    creative=directions(board) if creative_profile=='rural_horror' else {}
    status={r['shot']:r for r in review['direction']['shots']}
    existing={}
    for key,asset in sorted(assets.items()):
        settings=(asset.get('comfy_take') or {}).get('settings') or {}
        if settings.get('campaign_key'):
            existing.setdefault(settings['campaign_key'],[]).append(key)
    jobs=[];skipped=[];pixels=frames=render_frames=recoveries=0
    for shot in board['shots']:
        ident=shot['id'];n=shot['end']-shot['start']
        def skip(reason,**extra):
            skipped.append({'shot':ident,'reason':reason,**extra})
        if shot['selected'] is not None or not status[ident]['can_generate']:
            skip(status[ident].get('reason') or 'Preserve selected, suggested, protected or ineligible shot');continue
        assigned=[refs[k] for k in shot['references']]
        guidance=creative.get(ident)
        if guidance and guidance['missing']:
            skip('Assign reference kinds: '+', '.join(guidance['missing']));continue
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
            guidance['guidance'] if guidance else '',
            'Ordered visual references: '+roles if roles else '',
            'Preserve authored appearance and scene continuity.' if roles else '') if x)
        if len(prompt)>1800:
            skip('Combined prompt exceeds workflow budget');continue
        key=digest({'shot':ident,'start':shot['start'],'end':shot['end'],
                    'soundtrack':board['soundtrack'],'prompt':prompt,'recipe':recipe,
                    'references':assigned,'seed':seed})
        task={'shot':ident,'frames':n,'native_frames':native,'template':recipe['id'],
              'template_sha256':recipe['sha256'],'width':recipe['width'],'height':recipe['height'],
              'references':[r['id'] for r in assigned],
              'reference_versions':[r['version'] for r in assigned],
              'prompt':prompt,'seed':int(key[:12],16)%1000000000,'campaign_key':key,'action':'generate'}
        if guidance:task['creative_role']=guidance['role']
        if key in existing:
            registered={t['asset'] for t in shot['takes']}
            if any(k in registered for k in existing[key]):
                skip('Matching render already registered; review it or change seed for a retake');continue
            matches=[k for k in existing[key] if recoverable(assets[k],task)]
            if not matches:
                skip('Matching render needs manual provenance review',asset=existing[key][0]);continue
            task.update(action='recover',asset=matches[0]);cost=0
        if len(jobs)>=limit or frames+n>900 or pixels+cost>budget:
            skip('Deferred by workload limit');continue
        jobs.append(task);frames+=n;pixels+=cost
        if task['action']=='recover':recoveries+=1
        else:render_frames+=n
    result={'sequence_revision':revision,'board_revision':board['revision'],'jobs':jobs,
            'skipped':skipped,'frames':frames,'pixel_frames':pixels,'render_frames':render_frames,'recoveries':recoveries,
            'notice':'Review takes before selecting. Pixel-frames are a workload proxy, not a VRAM estimate.'}
    if creative:result['creative_profile']=creative_profile
    result['plan_id']=digest(result)
    return result
