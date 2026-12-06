import copy
import os
import subprocess
import pytest
import studio_cinematic_board as b


def fixture(tmp_path):
    p=tmp_path/'source.mp4';p.write_bytes(b'fixture')
    q=tmp_path/'music.wav';q.write_bytes(b'audio')
    a={'source':{'path':p,'duration':8,'has_video':True},'clip':{'path':p,'duration':8,'has_video':True,'approved_range':(30,210)},'score':{'path':q,'duration':8,'has_audio':True}}
    s={'base':{'frames':240},'layers':[{'id':'score','asset':'score','kind':'music','at':15,'offset':30,'length':180,'gain':.7,'fade_in':0,'fade_out':0,'duck':False}],'transitions':[]}
    cmd={'op':'save_plan','layer':'score','style':'narrative','shots':[{'start':0,'end':90,'framing':'wide','motion':'flow'},{'start':90,'end':180,'framing':'close','motion':'accent'}]}
    return a,s,cmd


def test_persistence_and_replan(tmp_path):
    a,s,cmd=fixture(tmp_path);st=b.Store(tmp_path)
    assert st.get()==b.new_board() and not st.path.exists()
    board=st.edit(0,cmd,s,a)
    board=st.edit(1,{'op':'reference','id':'hero','kind':'character','name':'Lead performer','asset':'clip','frame':30},s,a)
    board=st.edit(2,{'op':'assign','shot':1,'references':['hero']},s,a)
    assert b.Store(tmp_path).get()==board
    assert str(tmp_path) not in st.path.read_text()
    with pytest.raises(b.Conflict):st.edit(1,cmd,s,a)
    with pytest.raises(ValueError):st.edit(3,{**cmd,'shots':[{'start':0,'end':180,'framing':'wide','motion':'flow'}]},s,a)
    assert st.edit(3,cmd,s,a)['shots'][0]['references']==['hero']
    with pytest.raises(ValueError):st.edit(4,{'op':'reference','id':'hero','kind':'character','name':'Other','asset':'clip','frame':31},s,a)
    assert st.get()['revision']==4


def test_take_selection_and_placement(tmp_path):
    a,s,cmd=fixture(tmp_path);board=b.mutate(b.new_board(),cmd,s,a);original=copy.deepcopy(s)
    for offset,score in [(30,None),(60,.8)]:
        board=b.mutate(board,{'op':'take','shot':1,'asset':'clip','offset':offset},s,a,lambda *x:score)
    with pytest.raises(ValueError):b.mutate(board,{'op':'select','shot':1,'take':1},s,a)
    board=b.mutate(board,{'op':'select','shot':1,'take':2},s,a)
    result=b.prepare(board,s,a,[1]);assert result['actions'][0]['layer']=={'id':'board-shot-1','kind':'visual','asset':'clip','at':15,'length':90,'offset':60,'fade':0}
    assert s==original
    assert b.assembly_action(board,s,a,[1])=={'op':'assemble-picture','edits':[{'asset':'clip','at':15,'length':90,'offset':60}]}
    s['transitions']=[{'at':60,'half':3}]
    with pytest.raises(ValueError,match='overlaps'):b.prepare(board,s,a,[1])
    s['transitions']=[];s['layers'][0]['offset']=31
    with pytest.raises(ValueError,match='Soundtrack changed'):b.prepare(board,s,a,[1])
    s=original;a['clip']['path'].write_bytes(b'changed')
    assert b.review(board,s,a)['stale_takes']==[[1,1],[1,2]]
    with pytest.raises(ValueError,match='Take media changed'):b.prepare(board,s,a,[1])


def test_invalid_and_atomic_guard(tmp_path):
    a,s,cmd=fixture(tmp_path);st=b.Store(tmp_path);st.edit(0,cmd,s,a)
    for bad in [{'op':'take','shot':1,'asset':'clip','offset':150},{'op':'assign','shot':1,'references':['missing']},{'op':'reference','id':'../bad','kind':'prop','name':'Bad','asset':'clip','frame':30}]:
        with pytest.raises(ValueError):st.edit(1,bad,s,a,scanner=lambda *a:1.)
    def reject():raise RuntimeError('Sequence changed')
    with pytest.raises(RuntimeError):st.edit(1,{'op':'concept','text':'Concept'},s,a,guard=reject)
    a['clip']['scene_direction']={'at':0}
    with pytest.raises(ValueError,match='Scene Stage'):st.edit(1,{'op':'take','shot':1,'asset':'clip','offset':30},s,a,scanner=lambda *a:1.)
    assert st.get()['revision']==1 and st.get()['concept']==''
    assert not list(tmp_path.glob('.production-*'))


def test_real_take_measurement(tmp_path):
    a,s,cmd=fixture(tmp_path)
    for key,src in [('clip','testsrc2=s=320x180:r=30:d=8'),('black','color=black:s=320x180:r=30:d=8')]:
        p=tmp_path/(key+'.mp4');subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',src,'-c:v','libx264','-threads','1',str(p)],check=True)
        a[key]={'path':p,'duration':8,'has_video':True}
    board=b.mutate(b.new_board(),cmd,s,a)
    board=b.mutate(board,{'op':'take','shot':1,'asset':'black','offset':0},s,a)
    board=b.mutate(board,{'op':'take','shot':1,'asset':'clip','offset':0},s,a)
    assert board['shots'][0]['takes'][0]['quality'] is None
    assert board['shots'][0]['takes'][1]['quality']>=.35


def test_archive_preserves_authored_board(tmp_path):
    import json
    a,s,cmd=fixture(tmp_path);st=b.Store(tmp_path)
    st.edit(0,cmd,s,a);old=st.edit(1,{'op':'concept','text':'Scene one\nScene two'},s,a)
    fresh=st.archive(2)
    assert fresh['revision']==3 and fresh['shots']==[] and st.get()==fresh
    assert json.loads((tmp_path/'production-board-archive-2.json').read_text())==old
    with pytest.raises(b.Conflict):st.archive(2)
    with pytest.raises(ValueError):st.archive(3)
    assert st.edit(3,cmd,s,a)['revision']==4


def test_generated_take_qualification_preserves_manual_scores(tmp_path):
    a,s,cmd=fixture(tmp_path)
    p=tmp_path/'generated.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=black:s=320x180:r=30:d=3','-vf','drawbox=x=110:y=30:w=100:h=110:color=green:t=fill','-c:v','libx264','-threads','1',str(p)],check=True)
    a['generated']={'path':p,'duration':3.,'has_video':True,'blender_take':{'settings':{'frames':90},'shot':1}}
    board=b.mutate(b.new_board(),cmd,s,a)
    board=b.mutate(board,{'op':'take','shot':1,'asset':'clip','offset':30},s,a,lambda *args:.72)
    board=b.mutate(board,{'op':'take','shot':1,'asset':'generated','offset':0},s,a)
    assert board['shots'][0]['takes'][0]['quality']==.72
    assert board['shots'][0]['takes'][1]['quality']>=.35
