import copy
import pytest
import studio_cinematic_assembly as a


def base():
    return {'fps':30,'frames':120,'duration':4.,'pieces':[{'asset':'source','start':15,'length':45,'audio':'source','audio_start':15},{'asset':'source','start':90,'length':75,'audio':'voice','audio_start':10}],'changes':[]}


def assets():return {'source':{'duration':10,'has_video':True},'shot':{'duration':10,'has_video':True,'approved_range':(30,240)}}


def audio_map(b):return [(p['audio'],p['audio_start']+i if p['audio'] else 0) for p in b['pieces'] for i in range(p['length'])]
def picture_map(b):return [(p['asset'],p['start']+i) for p in b['pieces'] for i in range(p['length'])]


def test_preserve_audio_across_piece_boundaries():
    old=base();original=copy.deepcopy(old);new=a.assemble(old,[],[],assets(),[{'asset':'shot','at':20,'length':70,'offset':40}])
    assert old==original and new['frames']==old['frames'] and audio_map(new)==audio_map(old)
    assert picture_map(new)[:20]==picture_map(old)[:20] and picture_map(new)[90:]==picture_map(old)[90:]
    assert picture_map(new)[20:90]==[('shot',i) for i in range(40,110)]
    assert len(new['pieces'])==4


def test_protect_edits_and_transitions():
    old=base();edit={'asset':'shot','at':20,'length':70,'offset':40}
    with pytest.raises(ValueError,match='protected'):a.assemble(old,[{'kind':'tracked','at':10,'length':20}],[],assets(),[edit])
    with pytest.raises(ValueError,match='protected'):a.assemble(old,[],[{'at':45,'half':5}],assets(),[edit])
    with pytest.raises(ValueError,match='overlap'):a.assemble(old,[],[],assets(),[edit,{**edit,'at':40,'length':30}])
    with pytest.raises(ValueError,match='reviewed'):a.assemble(old,[],[],assets(),[{**edit,'offset':10}])
    with pytest.raises(ValueError,match='budget'):a.assemble(old,[],[],assets(),[edit],max_pieces=3)
    old['pieces'][1]['asset']='shot'
    with pytest.raises(ValueError,match='overwrite'):a.assemble(old,[],[],assets(),[edit])


def test_many_shots_do_not_use_overlay_slots():
    old={'fps':30,'frames':2400,'duration':80.,'pieces':[{'asset':'source','start':0,'length':2400,'audio':None,'audio_start':0}]}
    media={'shot':{'duration':80.,'has_video':True}}
    edits=[{'asset':'shot','at':i*30,'length':30,'offset':(79-i)*30} for i in range(80)]
    new=a.assemble(old,[],[],media,edits)
    assert len(new['pieces'])==80 and audio_map(new)==audio_map(old)
