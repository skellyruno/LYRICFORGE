import numpy as np
import pytest
import studio_mv_direction as direction
import studio_mv_rural as rural
import studio_mv_performance as performance
import studio_mv as mv


def analysis():
    return {'beats':[i*.5 for i in range(60)],'confidence':.8,'cues':[{'time':i*.5,'strength':.95} for i in range(60)],'bars':[{'start':0,'end':30,'energy':.8}]}


def test_palette_and_direction_preservation():
    for tone,rgb in [('red',(110,24,20)),('cyan',(20,95,130)),('neutral',(90,90,90)),('dark',(3,3,3))]:
        assert rural.classify(np.tile(rgb,(54,96,1)))==tone
    profile=direction.resolve('rural');assert rural.active(profile)
    assert not rural.active(direction.resolve('rural','clean',50))
    assert direction.resolve('original')['legacy']
    assert direction.resolve('rural',grade='off')['settings']['saturation']==1


def test_frame_clock_and_restraint():
    profile=direction.resolve('rural');cuts=direction.plan(analysis(),30,profile)
    assert cuts[0]['start']==0 and cuts[-1]['end']==30 and cuts[-1]['rural_role']=='closing'
    assert all(a['end']==b['start'] for a,b in zip(cuts,cuts[1:]))
    assert sum(round((c['end']-c['start'])*30) for c in cuts)==900
    assert cuts==direction.plan(analysis(),30,profile)
    accents=[c['start'] for c in cuts if c['rural_accent']];assert all(b-a>=8 for a,b in zip(accents,accents[1:]))
    assert not any(c['flash'] for c in cuts)
    src={'path':'source.mp4','duration':30.,'rural_palette':['red']*32+['neutral']*40+['cyan']*36+['dark']*12}
    segments,_=performance.synchronized_segments(cuts,src);before=[(s['start'],s['length']) for s in segments]
    report=rural.finish(segments,cuts,[src],profile)
    assert before==[(s['start'],s['length']) for s in segments]
    assert set(report['palettes'])=={'red','neutral','cyan','dark'}
    assert all(s['direction_settings']['contrast']==1 for s in segments if s['rural_palette']=='dark')
    assert segments[-1]['closing_hold']


def test_montage_palette_preference_and_split_segments():
    sources=[{'path':f'{k}.mp4','duration':30.,'rural_palette':[k]*120} for k in ('neutral','red','cyan')]
    cuts=[dict(start=i,end=i+1,rural_role=k,flash=False,strong=False) for i,k in enumerate(('establish','performance','contrast','performance'))]
    segments,_=mv.pick_segments(cuts,sources);assert [s['source'] for s in segments]==[0,1,2,1]
    first=dict(segments[0]);first['length']=.5;second=dict(first);second['start']+=.5
    split=[first,second,*segments[1:]];report=rural.finish(split,cuts,sources,direction.resolve('rural'))
    assert sum(report['palettes'].values())==len(split) and report['roles']['establish']==2


def test_emblem_budget_and_short_clock():
    events=[{'at':i*30,'role':'accent'} for i in range(1,60)];events=[{'at':0,'role':'opening'},*events,{'at':1800,'role':'ending'}]
    out=rural.limit_emblems(events,30);assert out[0]['role']=='opening' and out[-1]['role']=='ending';assert len(out)==5
    for frames in (4,5,10,30,45,90,180):
        cuts=direction.plan({},frames/30,direction.resolve('rural'))
        assert cuts[-1]['end']==frames/30 and all(c['end']>c['start'] for c in cuts)
