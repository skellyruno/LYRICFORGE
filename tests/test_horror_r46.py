import copy
import pytest
from studio_generation_campaign import plan
from studio_horror_direction import directions


def fixture():
    refs=[dict(id='hero',kind='character',name='Approved character',version='a'),dict(id='yard',kind='location',name='Approved yard',version='b')]
    shots=[dict(id=i+1,start=i*30,end=(i+1)*30,framing='medium',motion='accent' if i%2 else 'flow',selected=None,references=['yard','hero'],takes=[]) for i in range(32)]
    board=dict(revision=2,soundtrack={'at':0,'version':'score'},concept='A quiet rural nightmare',references=refs,shots=shots)
    review=dict(issues=[],direction={'shots':[{'shot':s['id'],'can_generate':True} for s in shots]})
    templates=[dict(id='local',references=2,width=640,height=360,fps=24,sha256='a'*64)]
    return board,4,{},review,templates


def test_reference_first_stable_horror_direction():
    args=fixture();b=args[0];before=copy.deepcopy(args);roles=directions(b);accents=[s['start'] for s in b['shots'] if roles[s['id']]['role']=='apparition']
    assert roles[1]['role']=='establish' and roles[32]['role']=='resolve' and len(accents)>1
    assert all(y-x>=240 for x,y in zip(accents,accents[1:]))
    p=plan(*args,direction='Slow camera',creative_profile='rural_horror',limit=6)
    assert p['jobs'][0]['creative_role']=='establish' and any(j['creative_role']=='apparition' for j in p['jobs'])
    assert all(j['references']==['yard','hero'] and 'Ordered visual references: 1: location Approved yard; 2: character Approved character' in j['prompt'] for j in p['jobs'])
    assert args==before
    standard=plan(*args,direction='Slow camera');assert standard==plan(*args,direction='Slow camera',creative_profile='standard')
    assert standard['plan_id']!=p['plan_id']
    args[0]['shots'][0]['selected']=1
    q=plan(*args,direction='Slow camera',creative_profile='rural_horror',limit=6)
    assert p['jobs'][1]['campaign_key']==q['jobs'][0]['campaign_key']
    assert all(j['shot']!=1 for j in q['jobs'])


def test_missing_reference_and_invalid_profile():
    args=fixture();args[0]['shots'][1]['references']=['hero'];args[0]['shots'][2]['references']=['yard']
    p=plan(*args,direction='Slow camera',creative_profile='rural_horror')
    assert {'shot':2,'reason':'Assign reference kinds: location'} in p['skipped']
    assert {'shot':3,'reason':'Assign reference kinds: character'} in p['skipped']
    with pytest.raises(ValueError,match='Unknown'):plan(*args,direction='Slow camera',creative_profile='invented')
