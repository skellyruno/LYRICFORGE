"""Read-only whole-film direction from saved, measured production evidence.

Preserve selections and the timeline. References are authored intentions,
not inferred identity. Greedy proposals are not globally optimal.
"""
from pathlib import Path
import math


def campaign(board, state, assets, review):
    shots=board['shots'];track=board['soundtrack']
    if not track or not shots:
        return {'shots':[], 'selected':0, 'suggested':0, 'unresolved':0, 'protected':0,
                'missing_character':0, 'missing_location':0, 'selected_reuse':[], 'ready_frames':0,
                'notice':'Save a soundtrack plan first.'}
    stale={tuple(x) for x in review['stale_takes']};stale_refs=set(review['stale_references'])
    refs={r['id']:r for r in board['references'] if r['id'] not in stale_refs}
    paths={}
    def source(key):
        if key not in paths:
            paths[key]=str(Path(assets[key]['path']).resolve()) if key in assets else None
        return paths[key]
    def measured(s,t):
        q=t.get('quality')
        return (s['id'],t['id']) not in stale and t['asset'] in assets and type(q) in (int,float) and math.isfinite(q) and 0<=q<=1 and t['length']==s['end']-s['start']
    used={};reuse=[]
    def conflicts(t):
        lo=t['offset'];hi=lo+t['length']
        return [ident for a,b,ident in used.get(source(t['asset']),[]) if lo<b and hi>a]
    def reserve(t,ident):
        used.setdefault(source(t['asset']),[]).append((t['offset'],t['offset']+t['length'],ident))
    # Honor every explicit selection before proposing any alternatives.
    for s in shots:
        t=next((t for t in s['takes'] if t['id']==s['selected']),None)
        if t is not None and measured(s,t):
            reuse.extend([other,s['id']] for other in conflicts(t) if other is not None)
            reserve(t,s['id'])
    protected=[(x['at'],x['at']+x['length']) for x in state['layers'] if x['kind'] not in ('music','stem','sfx')]
    protected.extend((t['at']-t['half'],t['at']+t['half']) for t in state['transitions'])
    cursor=0
    for piece in state['base'].get('pieces',[]):
        if piece['asset']!='source':
            protected.append((cursor,cursor+piece['length']))
            reserve({'asset':piece['asset'],'offset':piece['start'],'length':piece['length']},None)
        cursor+=piece['length']
    for x in state['layers']:
        if x['kind']=='visual':reserve(x,None)
    rows=[];previous=None;ready=0
    for s in shots:
        ident=s['id'];n=s['end']-s['start'];at=track['at']+s['start'];end=at+n
        assigned=[refs[k] for k in s['references'] if k in refs];kinds={r['kind'] for r in assigned}
        ref_paths={source(r['asset']) for r in assigned}
        blocked=end>state['base']['frames'] or any(at<b and end>a for a,b in protected)
        t=next((t for t in s['takes'] if t['id']==s['selected']),None)
        candidate=None;reason='review footage or generate a take'
        if blocked:status='protected';reason='Existing picture or transition; preserve it'
        elif review['issues']:status='stale';reason='Reload and resolve board media or timing changes'
        elif t is not None:
            status='selected' if measured(s,t) else 'unresolved';reason='Owner selection retained' if status=='selected' else 'Selected take needs new evidence'
            if status=='selected':candidate=t
        else:
            choices=[t for t in s['takes'] if measured(s,t) and not conflicts(t)]
            if choices:
                # Small source preference, never a character-match claim.
                def score(t):
                    key=source(t['asset']);return t['quality']+.03*(key in ref_paths)-.04*(key==previous)
                candidate=max(choices,key=lambda t:(score(t),t['quality'],-t['id']))
                status='suggested';reason='Measured quality, authored reference source and adjacent variety'
                reserve(candidate,ident)
            else:
                status='unresolved'
                if any(measured(s,t) for t in s['takes']):reason='Measured alternatives reuse reserved source footage'
                elif not 24<=n<=180:reason='Shot outside 0.8–6s take range; review storyboard timing'
                elif len(s['takes'])>=8:reason='Take slots full; review existing alternatives'
        if candidate is not None:
            previous=source(candidate['asset']);ready+=n
        else:previous=None
        rows.append({'shot':ident,'at':at,'length':n,'status':status,'take':candidate['id'] if candidate else None,
                     'reason':reason,'character': 'character' in kinds,'location':'location' in kinds,
                     'reference_count':len(assigned),'can_generate':status=='unresolved' and not review['issues'] and 24<=n<=180 and len(s['takes'])<8})
    return {'shots':rows,'selected':sum(r['status']=='selected' for r in rows),'suggested':sum(r['status']=='suggested' for r in rows),
            'unresolved':sum(r['status'] in ('unresolved','stale') for r in rows),'protected':sum(r['status']=='protected' for r in rows),
            'missing_character':sum(not r['character'] for r in rows),'missing_location':sum(not r['location'] for r in rows),
            'selected_reuse':reuse,'ready_frames':ready,
            'notice':'Advisory only. Missing references may be intentional; no identity, lip-sync, generation or artistic-quality inference. No edits applied.'}
