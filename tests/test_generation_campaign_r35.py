import copy
import pytest
from studio_generation_campaign import plan,claim,release,MAX_PIXELS


def fixture():
    refs=[dict(id='hero',kind='character',name='Hero',version='a'),
          dict(id='room',kind='location',name='Room',version='b')]
    shots=[dict(id=i,start=(i-1)*90,end=i*90,framing='medium',motion='flow',
                selected=None,references=['room','hero'],takes=[]) for i in range(1,5)]
    board=dict(revision=3,soundtrack={'at':0,'version':'music'},concept='Liminal horror',
               references=refs,shots=shots)
    review=dict(issues=[],direction={'shots':[{'shot':i,'can_generate':True} for i in range(1,5)]})
    templates=[dict(id='large',references=2,width=1280,height=720,fps=30,sha256='a'*64),
               dict(id='small',references=2,width=640,height=360,fps=24,sha256='b'*64)]
    return board,7,{},review,templates


def test_deterministic_order_clock_budget():
    args=fixture();before=copy.deepcopy(args)
    p=plan(*args,direction='Slow camera',limit=2)
    assert p==plan(*args,direction='Slow camera',limit=2)
    assert [j['shot'] for j in p['jobs']]==[1,2]
    j=p['jobs'][0]
    assert j['template']=='small' and j['native_frames']==72
    assert j['references']==['room','hero'] and j['reference_versions']==['b','a']
    assert '1: location Room; 2: character Hero' in j['prompt']
    assert p['frames']==180 and p['pixel_frames']==144*640*360
    assert len(p['skipped'])==2 and args==before
    assert not plan(*args,direction='Slow camera',budget=1)['jobs']


def test_protect_resume():
    args=fixture();b,rev,assets,review,templates=args
    b['shots'][0]['selected']=1
    review['direction']['shots'][1]['can_generate']=False
    p=plan(*args,direction='Slow camera')
    assert [j['shot'] for j in p['jobs']]==[3,4]
    assets['comfy-old']={'comfy_take':{'settings':{'campaign_key':p['jobs'][0]['campaign_key']}}}
    b['revision']+=1
    q=plan(*args,direction='Slow camera')
    assert [j['shot'] for j in q['jobs']]==[4]
    assert q['jobs'][0]['campaign_key']==p['jobs'][1]['campaign_key']
    assert any(x.get('asset')=='comfy-old' for x in q['skipped'])
    assert q['plan_id']!=p['plan_id']
    assert [j['shot'] for j in plan(*args,direction='Slow camera',seed=1)['jobs']]==[3,4]


def test_recipe_reference_revision():
    args=fixture();p=plan(*args,direction='Slow camera')
    args[4][1]['sha256']='c'*64
    q=plan(*args,direction='Slow camera')
    assert q['plan_id']!=p['plan_id'] and q['jobs'][0]['campaign_key']!=p['jobs'][0]['campaign_key']
    args[0]['references'][0]['version']='changed'
    r=plan(*args,direction='Slow camera')
    assert r['jobs'][0]['campaign_key']!=q['jobs'][0]['campaign_key']
    args[3]['issues']=['stale']
    with pytest.raises(ValueError,match='stale'):plan(*args,direction='Slow camera')


def test_reference_count_and_claim():
    args=fixture();args[4].clear()
    p=plan(*args,direction='Slow camera')
    assert not p['jobs'] and len(p['skipped'])==4
    with pytest.raises(ValueError):plan(*args,direction='Slow camera',budget=MAX_PIXELS+1)
    claim('project')
    try:
        with pytest.raises(ValueError,match='already running'):claim('project')
        claim('other');release('other')
    finally:release('project')
    claim('project');release('project')
