import json,subprocess
import pytest
import studio_mv_direction as d
import studio_mv as mv
import studio_beat as beat

def grid():
    return {'beats':[i*.5 for i in range(24)],'downbeat':0,'bars':[{'start':i,'end':i+2,'energy':.9 if i%4==0 else .3} for i in range(0,12,2)]}

def test_blend_endpoints_and_independent_overrides():
    a=d.resolve('golden','noir',0);b=d.resolve('golden','noir',100);m=d.resolve('golden','noir',50)
    for k in m['settings']:assert m['settings'][k]==pytest.approx((a['settings'][k]+b['settings'][k])/2)
    x=d.resolve('golden','noir',50,camera='off',grade='noir',accents='off')
    assert x['settings']['zoom']==x['settings']['accent']==0
    assert x['settings']['contrast']==b['settings']['contrast'] and x['settings']['pace']==m['settings']['pace']
    for args in [('bogus','noir',50),('golden','noir',101),('golden','noir',float('nan'))]:
        with pytest.raises(ValueError):d.resolve(*args)
    assert d.resolve()['legacy']
    assert d.plan(grid(),12,d.resolve(),'medium')==beat.plan_cuts(grid(),12,'medium')

def test_direction_pacing():
    plans=[d.plan(grid(),12,d.resolve('golden','noir',n)) for n in (0,50,100)]
    assert len(plans[0])<len(plans[1])<len(plans[2])
    for cuts in plans:
        assert cuts[0]['start']==0 and cuts[-1]['end']==12
        assert all(a['end']==b['start'] for a,b in zip(cuts,cuts[1:]))
        assert all(round(c['end']*30)-round(c['start']*30)>=4 for c in cuts)

def test_real_blended_render(tmp_path):
    def ff(*a):subprocess.run(['ffmpeg','-v','error','-y',*a],check=True)
    source=tmp_path/'clip.mp4';song=tmp_path/'song.wav'
    ff('-f','lavfi','-i','testsrc2=s=320x180:r=30:d=24','-c:v','libx264','-threads','2',str(source))
    ff('-f','lavfi','-i','sine=frequency=220:duration=12:sample_rate=48000',str(song))
    profile=d.resolve('golden','noir',65)
    cuts=d.plan(grid(),12,profile)
    segments,passes=mv.pick_segments(cuts,[{'path':source,'duration':24.,'activity':[]}])
    out=tmp_path/'blended.mp4'
    args,graph,_=mv.build_mv_render(song,segments,passes,320,180,30,out,['-c:v','libx264','-threads','2'],duration=12,script_name='mv_graph.txt',direction=profile)
    assert 'colorbalance=' in graph and 'eq=contrast=' in graph and 'fade=t=in' not in graph
    (tmp_path/'mv_graph.txt').write_text(graph)
    result=subprocess.run(args,cwd=tmp_path,capture_output=True,text=True)
    assert result.returncode==0,result.stderr[-2000:]
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out)]))
    v=next(s for s in probe['streams'] if s['codec_type']=='video')
    assert int(v['nb_frames'])==360 and abs(float(v['duration'])-12)<.034
    ff('-ss','3','-i',str(out),'-frames:v','1','music-direction-blend.jpg')
