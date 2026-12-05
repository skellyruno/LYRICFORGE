import copy
from studio_production_campaign import campaign


def fixture(tmp_path):
    assets={k:{'path':tmp_path/(k+'.mp4')} for k in ('a','b','c')}
    assets['alias']={'path':assets['a']['path']}
    def take(i,key,off,q):return dict(id=i,asset=key,offset=off,length=90,quality=q)
    shots=[dict(id=i,start=(i-1)*90,end=i*90,selected=None,references=[],takes=[]) for i in range(1,5)]
    shots[0]['takes']=[take(1,'a',0,.9),take(2,'b',0,.85)]
    shots[1]['takes']=[take(1,'alias',0,.99),take(2,'b',90,.7)]
    shots[1]['selected']=1
    shots[2]['takes']=[take(1,'b',0,.99),take(2,'c',0,.8)]
    shots[3]['takes']=[take(1,'c',90,None)]
    b=dict(shots=shots,soundtrack={'at':30},references=[dict(id='hero',kind='character',asset='a'),dict(id='room',kind='location',asset='b')])
    shots[0]['references']=['hero','room'];shots[1]['references']=['hero']
    s=dict(base={'frames':390,'pieces':[dict(asset='source',start=0,length=390)]},layers=[],transitions=[])
    return b,s,assets,dict(issues=[],stale_takes=[],stale_references=[])


def test_film_wide_reservations_and_immutability(tmp_path):
    b,s,a,r=fixture(tmp_path);before=copy.deepcopy((b,s,a,r));out=campaign(b,s,a,r)
    assert [(x['status'],x['take']) for x in out['shots']]==[('suggested',2),('selected',1),('suggested',2),('unresolved',None)]
    assert out['selected']==1 and out['suggested']==2 and out['ready_frames']==270
    assert out['missing_character']==2 and out['missing_location']==3
    assert out['shots'][-1]['can_generate'] and (b,s,a,r)==before


def test_protected_picture_and_stale_review(tmp_path):
    b,s,a,r=fixture(tmp_path);s['transitions']=[{'at':45,'half':4}]
    out=campaign(b,s,a,r);assert out['shots'][0]['status']=='protected' and out['protected']==1
    r['issues']=['changed'];r['stale_references']=['hero']
    out=campaign(b,s,a,r);assert out['suggested']==0 and out['missing_character']==4 and not any(x['can_generate'] for x in out['shots'])


def test_duplicate_manual_choices_are_reported_not_replaced(tmp_path):
    b,s,a,r=fixture(tmp_path);b['shots'][0]['selected']=1
    out=campaign(b,s,a,r);assert out['selected_reuse']==[[1,2]] and out['shots'][0]['take']==1 and out['shots'][1]['take']==1


def test_existing_footage_reserved(tmp_path):
    b,s,a,r=fixture(tmp_path);s['base']['pieces']=[dict(asset='b',start=0,length=30),dict(asset='source',start=30,length=360)]
    out=campaign(b,s,a,r);assert out['shots'][0]['status']=='unresolved' and out['shots'][2]['take']==2


def test_empty_and_determinism(tmp_path):
    b,s,a,r=fixture(tmp_path);assert campaign(b,s,a,r)==campaign(b,s,a,r)
    b['shots']=[];assert campaign(b,s,a,r)['shots']==[]


def test_changed_comfy_reference_order_not_recommended(tmp_path):
    b,s,a,r=fixture(tmp_path)
    b['references'][0]['version']='hero-v1';b['references'][1]['version']='room-v1'
    a['b']['comfy_take']={'shot':1,'references':['room','hero'],'settings':{'reference_versions':['room-v1','hero-v1']}}
    out=campaign(b,s,a,r)
    assert out['shots'][0]['status']=='unresolved'
    assert 'reference assignment' in out['shots'][0]['reason']
    b['shots'][0]['selected']=2
    out=campaign(b,s,a,r)
    assert out['shots'][0]['status']=='selected' and out['shots'][0]['reference_status']=='mismatch'
    assert all(p[0]!=1 for p in out['suggestions'])
