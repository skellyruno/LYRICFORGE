import subprocess
import pytest
import studio_cinematic_board as board
import studio_cinematic_scout as scout


def fixture(tmp_path):
    for name,pattern in [('good','testsrc2='),('dark','color=black')]:
        p=tmp_path/(name+'.mp4');subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',pattern+(':' if not pattern.endswith('=') else '')+'s=160x90:r=30:d=9','-c:v','libx264','-threads','1',str(p)],check=True)
    score=tmp_path/'score.wav';score.write_bytes(b'audio fixture')
    a={k:{'path':tmp_path/(k+'.mp4'),'duration':9,'has_video':True,'keywords':['performance','green']} for k in ['good','dark']}
    a['score']={'path':score,'duration':9,'has_audio':True}
    s={'base':{'frames':270,'pieces':[]},'layers':[{'id':'score','asset':'score','kind':'music','at':0,'offset':0,'length':180,'gain':1,'fade_in':0,'fade_out':0,'duck':False}],'transitions':[]}
    b=board.mutate(board.new_board(),{'op':'save_plan','layer':'score','style':'performance','shots':[{'start':0,'end':90,'framing':'wide','motion':'flow'},{'start':90,'end':180,'framing':'close','motion':'flow'}]},s,a)
    return a,s,b


def test_actual_scout_cache_and_nonmutation(tmp_path):
    a,s,b=fixture(tmp_path);r=scout.scout(tmp_path,b,s,a,1,'performance')
    assert r['decoded']>0 and r['cache_hits']==0 and r['candidates'] and all(x['asset']=='good' for x in r['candidates'])
    assert b['shots'][0]['takes']==[]
    z=scout.scout(tmp_path,b,s,a,1,'performance');assert z['decoded']==0 and z['cache_hits']==r['regions'] and z['candidates']==r['candidates']
    c=z['candidates'][0];b=board.mutate(b,{'op':'take','shot':1,'asset':c['asset'],'offset':c['offset']},s,a)
    b=board.mutate(b,{'op':'select','shot':1,'take':1},s,a)
    next_=scout.scout(tmp_path,b,s,a,2,'green');assert all(x['offset']>=c['offset']+90 or x['offset']+90<=c['offset'] for x in next_['candidates'])
    assert not scout.scout(tmp_path,b,s,a,2,'unrelated')['candidates']


def test_approved_long_ranges_and_change(tmp_path):
    a,s,b=fixture(tmp_path);a['good']['duration']=7200.;a['good']['approved_range']=(900,215000);del a['dark']
    def fake(path,start,n,duration):return [(0.8,start)]
    r=scout.scout(tmp_path,b,s,a,1,scan=fake)
    assert r['regions']==24 and r['decoded']==24 and all(900<=x['offset']<=215000-90 for x in r['candidates'])
    a['good']['path'].write_bytes(b'changed')
    r=scout.scout(tmp_path,b,s,a,1,scan=fake);assert r['decoded']==24 and r['cache_hits']==0
    def change(path,start,n,duration):a['good']['path'].write_bytes(b'another change');return [(0.8,start)]
    a['good']['path'].write_bytes(b'new')
    with pytest.raises(ValueError,match='changed'):scout.scout(tmp_path,b,s,a,1,scan=change)
