"""Reference-first Rural Nightmare prompt grammar; guidance, not generated identity.
No changes to shot clock or reference assignment. Decisions depend on full board,
not batch size, skip status or which takes have already been generated.
"""


def directions(board):
    shots=board['shots'];total=shots[-1]['end'];last=-240;result={}
    refs={r['id']:r for r in board['references']}
    for i,shot in enumerate(shots):
        ident=shot['id'];start,end=shot['start'],shot['end'];kinds={refs[k]['kind'] for k in shot['references']}
        # Preserve environment and character sources even for abstract accents.
        if i==0:role='establish'
        elif i==len(shots)-1:role='resolve'
        elif shot['motion']=='accent' and end-start<=45 and start>=90 and start-last>=240 and total-end>=75 and 'character' in kinds:
            role='apparition';last=start
        elif shot['framing']=='wide':role='environment'
        elif shot['framing']=='detail' and 'prop' in kinds:role='detail'
        else:role='performance'
        needed={'location'} if role in ('establish','environment','resolve') else {'character','location'} if role in ('apparition','performance') else {'prop','location'}
        missing=sorted(needed-kinds)
        prompts={
            'establish':'Establish the assigned location in an isolated, desaturated, overcast wide composition. Restrained movement; let the landscape create tension.',
            'resolve':'Return to the assigned location. Quiet sustained framing, subdued light, coherent environmental geometry. No surprise new character.',
            'environment':'Return to familiar environmental geometry and atmosphere. Muted charcoal and gray-blue; preserve location layout, no unrelated set.',
            'performance':'Preserve the assigned character costume, silhouette, proportions and location. Low angle or restrained push, deep crimson key with readable shadows; natural body movement.',
            'apparition':'Brief non-graphic supernatural interruption: one delayed silhouette or restrained translucent double of the assigned fictional character. Preserve the original character and location; no repeated strobe or extra characters.',
            'detail':'Isolated close detail of the assigned prop in the same environment. Cool cyan contrast, subtle focus or light motion; no invented text.'}
        result[ident]={'role':role,'missing':missing,'guidance':prompts[role]+' Keep the same approved reference appearance; no random symbols, captions or identity substitutions.'}
    return result
