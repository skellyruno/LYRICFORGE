"""Reference-first Analog Ritual editorial guidance, not identity inference."""

ENVIRONMENT={'forest','woods','nature','environment','foliage','tree','trees','branches','bark','fire','smoke','texture','ritual','landscape','leaves'}


def environment_match(asset):
    tags={w for v in asset.get('keywords',[]) if isinstance(v,str) for w in v.casefold().replace('-',' ').split()}
    return bool(tags & ENVIRONMENT)


def directions(board):
    shots=board['shots'];refs={r['id']:r for r in board['references']};out={};last=-240
    for i,s in enumerate(shots):
        kinds={refs[k]['kind'] for k in s['references']}
        if i==0:role='establish'
        elif i==len(shots)-1:role='resolve'
        elif s['motion']=='accent' and 'character' in kinds and s['start']-last>=240:
            role='double';last=s['start']
        elif s['framing']=='detail' and 'prop' in kinds:role='detail'
        elif s['framing']=='wide':role='environment'
        else:role='performance'
        required={'location'}|({'character'} if role in ('double','performance') else {'prop'} if role=='detail' else set())
        guidance={
            'establish':'Isolated extremely wide location composition; subdued forest greens and blue-black shadows. Leave room for an authored opening emblem.',
            'resolve':'Return to the approved environment; restrained sustained nature imagery, quiet closing composition and space for authored typography.',
            'environment':'Use the approved location geometry, branches, bark, foliage and natural light; no unrelated environment.',
            'detail':'Organic close-up of the assigned prop within the same environment, shallow focus and subtle movement.',
            'performance':'Isolated performance in the assigned environment; readable silhouette, muted greens and soft optical halation, no costume or identity substitutions.',
            'double':'Single purposeful mirrored composition or restrained delayed silhouette; preserve approved appearance and environment; no rapid flashes.'}[role]
        out[s['id']]={'role':role,'missing':sorted(required-kinds),'guidance':guidance+' No invented brand marks or text. Optical events are finished in the sequence editor.'}
    return out


def branding(state,assets,report,asset_id):
    """Opt-in reuse of an actual registered emblem; never overwrite picture layers."""
    if not asset_id:return []
    a=assets.get(asset_id,{})
    if not a.get('emblem_take') or not a.get('has_video'):raise ValueError('Choose a registered emblem take')
    frames=int(a['emblem_take']['settings']['frames']);actions=[]
    used=[(x['at'],x['at']+x['length']) for x in state['layers'] if x['kind'] not in ('music','stem','sfx')]
    used += [(t['at']-t['half'],t['at']+t['half']) for t in state['transitions']]
    cursor=0
    for piece in state.get('base',{}).get('pieces',[]):
        if piece['asset']!='source':used.append((cursor,cursor+piece['length']))
        cursor+=piece['length']
    for w in report['branding_windows']:
        n=min(frames,w['length'],90);at=w['at'] if w['role']!='closing' else w['at']+w['length']-n
        ident='ritual-emblem-'+w['role'];
        if n<24 or len(state['layers'])+len(actions)>=12 or any(x['id']==ident for x in state['layers']) or any(at<b and a0<at+n for a0,b in used):continue
        actions.append({'op':'put','layer':{'id':ident,'kind':'visual','asset':asset_id,'at':at,'length':n,'offset':0,'fade':0,'fade_in':4,'fade_out':4}})
        used.append((at,at+n))
    return actions
