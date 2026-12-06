import copy
import struct
import pytest
import studio_cinematic_tracks as c


def scene():
    def track(name):
        lo, hi = c.FIELDS[name]
        return [dict(frame=0,value=lo,ease='spline',locked=True),
                dict(frame=24,value=(lo+hi)/2,ease='spline',locked=False),
                dict(frame=48,value=hi,ease='smooth',locked=True)]
    return dict(schema=2,template='lock',frames=49,fps=24,tracks={k:track(k) for k in c.FIELDS})


def test_curves_and_payload():
    s=scene(); rows=c.samples(s)
    assert len(rows)==49 and rows[0]==tuple(v[0] for v in c.FIELDS.values())
    assert rows[-1]==tuple(v[1] for v in c.FIELDS.values())
    assert all(a[0]<=b[0] for a,b in zip(rows,rows[1:]))
    assert abs((rows[24][0]-rows[23][0])-(rows[25][0]-rows[24][0]))<1e-9
    assert len(c.renderer_payload(s))==49*24
    assert struct.unpack('=6f',c.renderer_payload(s)[-24:])==tuple(float(x) for x in rows[-1])


def test_independent_retime_and_holds():
    s=scene(); original=copy.deepcopy(s)
    r=c.retime(s,[{'frame':32,'strength':1.}],channels=['motion'])
    assert r['scene']['tracks']['motion'][1]['frame']==26
    assert all(r['scene']['tracks'][k]==s['tracks'][k] for k in c.FIELDS if k!='motion')
    assert s==original
    s['tracks']['motion'][0]['ease']='hold'
    assert c.retime(s,[{'frame':32,'strength':1.}])['scene']==s
    assert c.sample(s,23)[2]==0


def test_reverse_spline_no_overshoot_and_invalid_values():
    s=scene(); s['tracks']['motion'][-1]['value']=0
    assert all(0<=r[2]<=1 for r in c.samples(s))
    for bad in (True,float('nan'),3):
        t=copy.deepcopy(s);t['tracks']['camera'][1]['value']=bad
        with pytest.raises(ValueError):c.validate(t)
    with pytest.raises(ValueError):c.retime(s,[{'frame':30,'strength':float('nan')}])
    with pytest.raises(ValueError):c.retime(s,[],channels=['shell'])


def test_legacy_sample_equivalence():
    s=scene();old={'schema':1,'template':'lock','frames':49,'fps':24,'keys':[]}
    for i in range(3):
        old['keys'].append({'frame':i*24,'ease':'smooth',**{k:s['tracks'][k][i]['value'] for k in c.FIELDS}})
    t=c.from_legacy(old)
    assert c.sample(t,12)==pytest.approx(tuple((v[0]*.75+v[1]*.25) for v in c.FIELDS.values()))


def test_review_uses_audible_overlap_and_source_offset():
    import studio_cinematic_track_review as r
    s=scene(); state={'base':{'frames':240},'layers':[{'id':'score','kind':'music','gain':.8,'asset':'score','at':20,'length':80,'offset':50}]}
    assets={'score':{'path':'registered.wav'}}; original=copy.deepcopy(state)
    def detect(path,offset,seconds):
        assert path=='registered.wav' and offset==2 and seconds==pytest.approx(62/30)
        return [{'frame':32,'strength':1.},{'frame':62,'strength':1.}]
    result=r.review(state,assets,s,'score',30,['motion'],6,detector=detect)
    assert result['scene']['tracks']['motion'][1]['frame']==26
    assert result['cue_count']==1 and state==original
    state['layers'][0]['gain']=0
    with pytest.raises(ValueError):r.review(state,assets,s,'score',30,['motion'],6,detector=detect)
