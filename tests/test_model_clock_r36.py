import json
import pytest
from studio_comfy_takes import native_frames,read_template,bind,catalog
from studio_generation_campaign import plan
from test_generation_campaign_r35 import fixture


def test_native_clock_rounds_up_and_bounds():
    t={'fps':24,'frame_grid':{'first':17,'step':8,'last':81}}
    assert native_frames(t,90)==73
    assert native_frames(t,24)==25
    with pytest.raises(ValueError,match='frame grid'):native_frames(t,180)
    with pytest.raises(ValueError,match='frame grid'):native_frames({'fps':24,'frame_grid':{'first':129,'step':8,'last':129}},24)
    assert native_frames({'fps':24},90)==72


def test_descriptor_roundtrip(tmp_path,monkeypatch):
    t={'graph':{'1':{'class_type':'Fixture','inputs':{'text':'$SKELL_TEXT','seed':'$SKELL_SEED','frames':'$SKELL_FRAMES'}}},'output_node':'1','fps':24,'width':640,'height':360,'references':0,'frame_grid':{'first':17,'step':8,'last':81}}
    p=tmp_path/'clock.json';p.write_text(json.dumps(t));monkeypatch.setenv('SKELL_COMFY_WORKFLOWS',str(tmp_path));monkeypatch.setenv('SKELL_COMFY_PORT','8188')
    loaded,version=read_template(p)
    assert catalog(versions=True)[0]['frame_grid']==t['frame_grid']
    assert bind(loaded,'test',1,90,[])['1']['inputs']['frames']==73
    assert catalog(versions=True)[0]['sha256']==version
    for grid in ({'first':True,'step':8,'last':81},{'first':17,'step':8,'last':80},{'first':17,'step':0,'last':81},None):
        p.write_text(json.dumps({**t,'frame_grid':grid}));assert catalog()==[]
        with pytest.raises(ValueError,match='grid'):read_template(p)


def test_recipe_selection_uses_rounded_native_cost_and_explicit_pin():
    args=fixture();small=args[4][1];small['frame_grid']={'first':17,'step':8,'last':65}
    p=plan(*args,direction='Slow camera',limit=1)
    assert p['jobs'][0]['template']=='large' and p['jobs'][0]['native_frames']==90
    assert not plan(*args,direction='Slow camera',recipe_id='small')['jobs']
    with pytest.raises(ValueError,match='unavailable'):plan(*args,direction='Slow camera',recipe_id='missing')
    small['frame_grid']['last']=81
    q=plan(*args,direction='Slow camera',limit=1)
    assert q['jobs'][0]['template']=='small' and q['jobs'][0]['native_frames']==73
    assert q['pixel_frames']==73*640*360
    assert plan(*args,direction='Slow camera',limit=1,recipe_id='large')['jobs'][0]['template']=='large'
