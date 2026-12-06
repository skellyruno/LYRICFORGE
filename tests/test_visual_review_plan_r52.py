from studio_visual_review_plan import plan, visible_ranges


def test_visible_intervals_and_base_cut():
    s={'base':{'pieces':[{'asset':'source','start':0,'length':30}, {'asset':'alt','start':15,'length':90}]},
       'layers':[{'kind':'title','id':'title','at':45,'length':50}], 'transitions':[]}
    rows,unsupported=plan(s)
    assert rows[0]['id']=='base-cut-2' and rows[0]['offset']==15
    assert len(rows[0]['points'])==2 and all(31<=p<45 or 95<=p<119 for p in rows[0]['points'])
    assert unsupported=={'cinematic':1,'participant':0,'other':0}
    assert visible_ranges(0,10,[(2,5),(4,8)])==[(0,2),(8,10)]


def test_layer_order_and_effects():
    def v(id,**kw):return {'kind':'visual','id':id,'at':0,'length':90,'offset':0,'asset':id,'fade':0,**kw}
    s={'base':{'pieces':[]},'layers':[v('bottom'),v('top',effects={})], 'transitions':[]}
    rows,unsupported=plan(s)
    assert rows[0]['points']==[] and unsupported['cinematic']==1
    s['layers']=[v('top'),{'kind':'participant','id':'person','at':0,'length':90}]
    rows,unsupported=plan(s)
    assert len(rows[0]['points'])==2 and unsupported['participant']==1


def test_spread_budget_across_ranges():
    s={'base':{'pieces':[]}, 'transitions':[], 'layers':[
       {'kind':'visual','id':str(i),'at':i*30,'length':30,'offset':0,'asset':str(i),'fade':0} for i in range(12)]}
    rows,_=plan(s)
    assert all(len(r['points'])==1 for r in rows)
    rows,_=plan(s,budget=4)
    assert sum(bool(r['points']) for r in rows)==4
