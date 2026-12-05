import hashlib
import threading
import pytest
from studio_generation_campaign import plan, recoverable
from test_generation_campaign_r35 import fixture
import studio_comfy_takes as c


def asset(task):
    return {'has_video':True,'comfy_take':{'shot':task['shot'],'references':task['references'],
        'settings':{**{k:task[k] for k in ('campaign_key','template','template_sha256','frames','native_frames','width','height','seed','reference_versions')},
        'prompt_sha256':hashlib.sha256(task['prompt'].encode()).hexdigest(),
        'reference_sha256':['a'*64 for _ in task['references']]}}}


def test_recovery_cost_and_provenance():
    args=fixture();first=plan(*args,direction='Slow camera',limit=1)['jobs'][0]
    args[2]['comfy-recovered']=asset(first)
    p=plan(*args,direction='Slow camera',limit=2,budget=1)
    assert len(p['jobs'])==1 and p['jobs'][0]['asset']=='comfy-recovered'
    assert p['jobs'][0]['action']=='recover' and p['pixel_frames']==0 and p['render_frames']==0 and p['recoveries']==1
    assert recoverable(args[2]['comfy-recovered'],first)
    args[2]['comfy-recovered']['comfy_take']['references']=['hero','room']
    assert not recoverable(args[2]['comfy-recovered'],first)
    p=plan(*args,direction='Slow camera',limit=1)
    assert p['jobs'][0]['shot']==2 and p['skipped'][0]['asset']=='comfy-recovered'


def test_no_duplicate_registered_or_selected_take():
    args=fixture();first=plan(*args,direction='Slow camera',limit=1)['jobs'][0]
    args[2]['comfy-recovered']=asset(first)
    args[0]['shots'][0]['takes']=[{'asset':'comfy-recovered'}]
    p=plan(*args,direction='Slow camera',limit=1)
    assert p['jobs'][0]['shot']==2 and 'registered' in p['skipped'][0]['reason']
    args[0]['shots'][0]['selected']=1
    assert plan(*args,direction='Slow camera',limit=1)['jobs'][0]['shot']==2


def test_one_local_render_at_a_time_and_unlock_after_failure(monkeypatch,tmp_path):
    entered=threading.Event();finish=threading.Event();errors=[]
    def work(*a,**kw):
        entered.set();assert finish.wait(3);raise RuntimeError('fixture failure')
    monkeypatch.setattr(c,'_render',work)
    def invoke():
        try:c.render('x','x',1,24,[],tmp_path/'a')
        except RuntimeError as e:errors.append(str(e))
    t=threading.Thread(target=invoke);t.start()
    try:
        assert entered.wait(3)
        with pytest.raises(ValueError,match='busy'):c.render('x','x',1,24,[],tmp_path/'b')
    finally:finish.set();t.join(3)
    assert errors==['fixture failure'] and not t.is_alive()
    monkeypatch.setattr(c,'_render',lambda *a,**kw:'ok')
    assert c.render('x','x',1,24,[],tmp_path/'c')=='ok'
