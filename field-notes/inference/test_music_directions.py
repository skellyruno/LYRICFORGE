import json,subprocess
import pytest
import studio_mv_direction as d
import studio_mv as mv
import studio_beat as beat

def grid():
    return {'beats':[i*.5 for i in range(24)],'downbeat':0,'bars':[{'start':i,'end':i+2,'first_beat':i*2,'energy':.9 if i%4==0 else .3} for i in range(0,12,2)]}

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

def test_subsecond_tracking(tmp_path):
    from test_tracked_graphic import footage
    from studio_planar_track import track
    import studio_tracked_graphic as graphic
    path=tmp_path/'short.mp4';footage(path)
    r=track(path,0,.4,[.16,.20,.58,.56],mode='perspective')
    assert len(r['frames'])==12
    layer=dict(at=0,length=12,region=[.16,.20,.58,.56],style='scene',mode='perspective',aspect='landscape',text='SKELL')
    result=graphic.write_frames(path,tmp_path/'frames',layer,640,360)
    assert result['frames']==12
    assets={'source':dict(path=path,duration=2.,has_video=True,has_audio=False)}
    import studio_sequence as seq
    state=seq.initial(assets)
    picture=graphic.preview_frame(state,assets,0,640,360)
    _,rows,count,message=graphic.discover(state,assets,0,640,360,'surface',picture,12)
    assert rows and count==12 and not message

def test_new_directions_sections_and_cues():
    from studio_mv_music import cues,sections,energy_boundaries
    import numpy as np
    rate=11025;y=np.zeros(rate*6,np.float32)
    for t in (.5,1.5,2.5,3.5,4.5):
        i=int(t*rate);x=np.arange(256)/rate;y[i:i+256]=np.sin(x*2*np.pi*100)*np.exp(-x*80)
    events=cues(y)
    assert all(any(abs(c['time']-t)<.05 for c in events) for t in (.5,1.5,2.5,3.5,4.5))
    assert cues(np.zeros(rate*2,np.float32))==[]
    a=grid();a['bpm']=120;a['cues']=events;a['energy_boundaries']=energy_boundaries(a)
    profile=d.resolve('emerald','daylight',35)
    cuts=d.plan(a,12,profile,timing='adaptive',opening='daylight',ending='noir')
    assert cuts[0]['start']==0 and cuts[-1]['end']==12
    assert all(x['end']==y['start'] for x,y in zip(cuts,cuts[1:]))
    assert {c['section'] for c in cuts}=={'opening','body','ending'}
    assert cuts[0]['direction_settings']==d.resolve('daylight')['settings']
    assert cuts[-1]['direction_settings']==d.resolve('noir')['settings']

def test_emblem_actual_render(tmp_path):
    from pathlib import Path
    from PIL import Image
    import studio_mv_emblem as em
    import numpy as np
    def ff(*a):subprocess.run(['ffmpeg','-v','error','-y',*a],check=True)
    source=tmp_path/'clip.mp4';song=tmp_path/'song.wav'
    ff('-f','lavfi','-i','color=c=0x405070:s=320x180:r=30:d=16','-c:v','libx264','-threads','2',str(source))
    ff('-f','lavfi','-i','sine=frequency=220:duration=12:sample_rate=48000',str(song))
    profile=d.resolve('emerald','daylight',35,camera='off',grade='off',accents='off')
    cuts=d.plan(grid(),12,profile)
    settings=em.config('reveal','overlay','reveal')
    events=em.schedule(grid(),cuts,12,30,settings)
    assert events[0]['at']==0 and events[-1]['at']+events[-1]['frames']==360
    assert all(a['at']+a['frames']<=b['at'] for a,b in zip(events,events[1:]))
    assert em.schedule(grid(),cuts,12,30,em.config())==[]
    images=em.artwork(Path('static/skelly-skull.png').resolve(),tmp_path,320,180,settings)
    segments,passes=mv.pick_segments(cuts,[{'path':source,'duration':16.,'activity':[]}])
    out=tmp_path/'emblem.mp4'
    args,graph,_=mv.build_mv_render(song,segments,passes,320,180,30,out,['-c:v','libx264','-threads','2'],duration=12,script_name='mv_graph.txt',direction=profile,emblem_events=events,emblem_images=images)
    (tmp_path/'mv_graph.txt').write_text(graph)
    result=subprocess.run(args,cwd=tmp_path,capture_output=True,text=True,timeout=90)
    assert result.returncode==0,result.stderr[-2000:]
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out)]))
    v=next(s for s in probe['streams'] if s['codec_type']=='video')
    assert int(v['nb_frames'])==360
    def frame(t,name):
        p=tmp_path/name;ff('-ss',str(t),'-i',str(out),'-frames:v','1',str(p))
        return np.asarray(Image.open(p).convert('RGB'))
    first=frame(.1,'first.png');reveal=frame(.8,'reveal.png');body=frame(2,'body.png')
    assert first[0:20,0:20].mean()<20 and body[0:20,0:20].mean()>40
    assert first[65:115,135:185].std()>5
    assert reveal[0:20,0:20].mean()>first[0:20,0:20].mean()+10
    assert abs(float(first[65:115,135:185,0].mean())-float(first[65:115,135:185,1].mean()))<5
    outro=frame(11.9,'outro.png')
    assert outro[:20,:20].mean()<20
    Image.fromarray(np.concatenate([first,reveal,body,outro],axis=1)).save('music-emblem-proof.png')
    import shutil
    shutil.copyfile(out,'music-emblem-proof.mp4')

def test_late_signature_schedule_and_calibrated_strength():
    import studio_mv_emblem as em
    a=grid();a['cues']=[{'time':3.4,'strength':.9,'band':'bass'}]
    cuts=d.plan(a,12,d.resolve('golden'))
    events=em.schedule(a,cuts,12,30,em.config('late_reveal','insert','card'))
    assert events[0]['at']==102 and events[0]['mode']=='reveal'
    assert all(x['at']+x['frames']<=y['at'] for x,y in zip(events,events[1:]))
    assert all(y['at']-x['at']>=180 for x,y in zip([e for e in events if e['role']=='accent'],[e for e in events if e['role']=='accent'][1:]))

def test_phrase_change():
    import numpy as np
    from studio_mv_music import phrase_candidates
    rate=11025;t=np.arange(rate*24)/rate;y=np.sin(2*np.pi*90*t)*.3;y[rate*12:]=np.sin(2*np.pi*1500*t[rate*12:])*.3
    a={'bars':[{'start':i,'end':i+2} for i in range(0,24,2)]}
    assert any(abs(x['time']-12)<=2 for x in phrase_candidates(y,a));assert phrase_candidates(np.zeros_like(y),a)==[]

def test_independent_emblem_palette(tmp_path):
    import studio_mv_emblem as em
    from pathlib import Path
    from PIL import Image
    import numpy as np
    settings=em.config('card','overlay','card',ink='alternate')
    a=grid();cuts=d.plan(a,12,d.resolve('golden'))
    events=em.schedule(a,cuts,12,30,settings)
    assert [x['ink'] for x in events]==['original' if i%2==0 else 'white' for i in range(len(events))]
    images=em.artwork(Path('static/skelly-skull.png'),tmp_path,320,180,settings)
    original=np.array(Image.open(images['original:reveal']))
    white=np.array(Image.open(images['white:reveal']))
    assert np.array_equal(original[:,:,3],white[:,:,3])
    assert not np.array_equal(original[:,:,:3],white[:,:,:3])
    args=[];parts=[]
    em.graph(args,parts,'base',events,images,30,1)
    for event in events:assert str(images[event['ink']+':'+event['mode']]) in args
    for ink in ('green','red','gold'):
        path=em.artwork(Path('static/skelly-skull.png'),tmp_path,320,180,em.config(ink=ink))['reveal']
        im=np.array(Image.open(path));assert np.any(im[:,:,3]>0)
    with pytest.raises(ValueError):em.config(ink='unsupported')

def test_performance_source_clock_and_decisions():
    import studio_mv_performance as p
    cuts=[dict(start=0.,end=1.,strong=True),dict(start=1.,end=2.,strong=True)]
    src=dict(path='clip.mp4',duration=3.,motion=[dict(time=x,valid=True,area=.05,span=.2) for x in (.25,.5,.75)]+[dict(time=x,valid=True,area=.13,span=.5) for x in (1.25,1.5,1.75)])
    segments,passes=p.synchronized_segments(cuts,src)
    assert [s['start'] for s in segments]==[0.,1.] and len(passes)==1
    assert p.annotate(segments,[src],cuts)==dict(wide=1,echo=1,hold=0)
    assert p.decision([],0,1,accent=True)=='hold'
    assert p.decision(src['motion'],0,1,accent=False)=='hold'
    with pytest.raises(ValueError):p.synchronized_segments(cuts,dict(src,duration=1.))
    with pytest.raises(ValueError):p.synchronized_segments([cuts[0],dict(start=1.2,end=2)],src)

def test_custom_emblem_upload_and_rotation(tmp_path):
    import studio_mv_emblem as em
    from PIL import Image
    import numpy as np
    marks=[]
    for i in range(2):
        a=Image.new('RGBA',(32,32));a.paste((20+i*200,150,40,255),(4,4,24+i*4,24))
        src=tmp_path/f'raw{i}.png';a.save(src);dest=tmp_path/f'mark{i}.png';em.sanitize_upload(src,dest);marks.append(dest)
    settings=em.config('card','off','card',ink='custom',hex_color='#663399')
    images=em.artwork(marks,tmp_path,320,180,settings);events=em.schedule(grid(),[],12,30,settings)
    for i,event in enumerate(events):event['asset']=i
    args=[];parts=[];em.graph(args,parts,'base',events,images,30,1)
    assert str(images['0:card']) in args and str(images['1:card']) in args
    mark=np.array(Image.open(images['0:reveal']));assert np.all(mark[mark[:,:,3]==255,:3]==[102,51,153])
    opaque=tmp_path/'opaque.png';Image.new('RGB',(32,32)).save(opaque)
    with pytest.raises(ValueError):em.sanitize_upload(opaque,tmp_path/'bad.png')
    with pytest.raises(ValueError):em.config(ink='custom',hex_color='invalid')

def test_real_performance_render(tmp_path):
    import studio_mv_performance as p
    def ff(*a):subprocess.run(['ffmpeg','-v','error','-y',*a],check=True)
    source=tmp_path/'clip.mp4';song=tmp_path/'song.wav'
    ff('-f','lavfi','-i','testsrc2=s=320x180:r=30:d=12','-c:v','libx264','-threads','2',str(source))
    ff('-f','lavfi','-i','sine=frequency=220:duration=12:sample_rate=48000',str(song))
    profile=d.resolve('signature')
    cuts=[dict(start=0.,end=4.,strong=True),dict(start=4.,end=8.,strong=True),dict(start=8.,end=12.,strong=False)]
    segments,passes=p.synchronized_segments(cuts,dict(path=source,duration=12))
    for row,kind in zip(segments,['wide','echo','hold']):row['performance']=kind
    out=tmp_path/'performance.mp4'
    args,graph,_=mv.build_mv_render(song,segments,passes,320,180,30,out,['-c:v','libx264','-threads','2'],duration=12,direction=profile)
    assert 'tmix=frames=3' in graph and 'pad=320:180' in graph and 'force_original_aspect_ratio=decrease' in graph
    (tmp_path/'mv_graph.txt').write_text(graph)
    r=subprocess.run(args,cwd=tmp_path,capture_output=True,text=True,timeout=90)
    assert r.returncode==0,r.stderr[-2000:]
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out)]))
    assert int(next(s for s in probe['streams'] if s['codec_type']=='video')['nb_frames'])==360
    ff('-ss','2','-i',str(out),'-frames:v','1','performance-direction-proof.jpg')

def test_lowlight_and_coalesce():
    import studio_mv_performance as p
    assert p.lowlight_grade([dict(luma=14,highlight=55)]*10)=='recover'
    assert p.lowlight_grade([dict(luma=12,highlight=190)]*10)=='none'
    assert p.lowlight_grade([dict(luma=0,highlight=0)]*10)=='none'
    cuts=[dict(start=0.,end=1.),dict(start=1.,end=2.),dict(start=2.,end=3.)]
    segments,_=p.synchronized_segments(cuts,dict(path='test.mp4',duration=3.))
    for seg,kind in zip(segments,['wide','wide','echo']):seg['performance']=kind;seg['tone']='recover'
    q=p.coalesce(segments)
    assert len(q)==2 and q[0]['length']==2 and q[1]['start']==2

def test_native_1080p_clock_and_copy(tmp_path):
    import studio_mv_performance as p
    import numpy as np
    def ff(*a):subprocess.run(['ffmpeg','-v','error','-y',*a],check=True)
    clip=tmp_path/'clip.mp4';song=tmp_path/'song.m4a';out=tmp_path/'out.mp4'
    ff('-f','lavfi','-i','testsrc2=s=1920x1080:r=30:d=3','-c:v','libx264','-preset','ultrafast','-threads','2',str(clip))
    ff('-f','lavfi','-i','sine=f=440:d=3:sample_rate=48000','-c:a','aac',str(song))
    assert mv.validate_audio_copy(song)=='aac'
    cuts=[dict(start=0.,end=19/30),dict(start=19/30,end=57/30),dict(start=57/30,end=3.)]
    segs,passes=p.synchronized_segments(cuts,dict(path=clip,duration=3.))
    for seg,kind in zip(segs,['wide','echo','hold']):seg['performance']=kind
    args,graph,_=mv.build_mv_render(song,segs,passes,1920,1080,30,out,['-c:v','libx264','-preset','ultrafast','-threads','2'],duration=3.,direction=d.resolve('signature'),audio_copy=True)
    args[1:1]=['-filter_complex_threads','2']
    (tmp_path/'mv_graph.txt').write_text(graph)
    res=subprocess.run(args,cwd=tmp_path,capture_output=True,text=True,timeout=120)
    assert res.returncode==0,res.stderr[-2000:]
    data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out)]))
    picture=next(x for x in data['streams'] if x['codec_type']=='video')
    assert (int(picture['nb_frames']),picture['width'],picture['height'])==(90,1920,1080)
    def pcm(path):return subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-map','0:a:0','-t','2.8','-f','s16le','pipe:1'])
    assert pcm(song)==pcm(out)
    ff('-ss','0.4','-i',str(out),'-frames:v','1','performance-1080p-proof.jpg')

def test_narrative_non_grid_and_phrase_guard():
    import numpy as np
    import studio_mv_narrative as n
    from studio_mv_direction import plan,resolve
    r=11025;x=np.arange(r*12)/r
    y=np.sin(2*np.pi*110*x)*.2
    y[r*6:]=np.sin(2*np.pi*1200*x[r*6:])*.4
    sections=n.acoustic_sections(y)
    assert any(abs(c['time']-6)<1 for c in sections)
    assert n.acoustic_sections(np.zeros(r*12))==[]
    words=[dict(start=2,end=2.3,text='one',probability=.9),dict(start=2.4,end=3.1,text='two.',probability=.9),dict(start=4,end=4.4,text='uncertain',probability=.1)]
    phrases=n.phrase_ends(words,12);assert len(phrases)==1 and phrases[0]['time']==3.1
    a={'cues':[dict(time=2.7,strength=.9)],'narrative_sections':sections,'vocal_phrases':phrases,'confidence':0}
    cuts=plan(a,12,resolve('ritual'),timing='vocal')
    assert cuts[0]['start']==0 and cuts[-1]['end']==12
    assert all(x['end']==y['start'] for x,y in zip(cuts,cuts[1:]))
    assert not any(c['start']==2.7 for c in cuts)
    assert all(not c['flash'] for c in cuts)

def test_narrative_lighting_guard():
    import studio_mv_narrative as n
    rows=[dict(time=i*.25,luma=8,highlight=26,p99=100) for i in range(8)]
    assert n.visual_state(rows,0,2)=='selective_light'
    s=[dict(source=0,start=0,length=2,hold=0,performance='echo',flash=True,tone='recover')]
    assert n.annotate_visual(s,[dict(motion=rows)])=={'selective_light':1}
    assert s[0]['performance']=='hold' and s[0]['tone']=='none' and not s[0]['flash']

def test_scratch_alignment_rejection_and_coverage():
    import numpy as np
    import studio_mv_alignment as a
    rng=np.random.default_rng(34);reference=rng.normal(size=(600,5)).astype(np.float32)
    match=a.align(reference,reference[73:233]+rng.normal(0,.08,(160,5)))
    assert match and abs(match['offset']-73*a.HOP/a.RATE)<.001
    assert a.align(reference,rng.normal(size=(160,5))) is None
    repeated=np.tile(reference[:160],(4,1))
    assert a.align(repeated,reference[:160]) is None
    sources=[dict(path='a.mp4',duration=7,alignment=dict(offset=0)),dict(path='b.mp4',duration=8,alignment=dict(offset=4))]
    cuts=[dict(start=0,end=12,strong=True)]
    segments,passes=a.aligned_segments(cuts,sources)
    assert len(segments)==2 and len(passes)==2
    assert segments[0]['length']==7 and segments[1]['start']==3 and segments[1]['length']==5
    assert segments[1]['song_start']==7 and not segments[1]['strong']
    assert all(x['clock_locked'] and x['hold']==0 for x in segments)
    import studio_mv_performance as p
    assert sum(p.annotate(segments,sources,cuts).values())==2
    with pytest.raises(ValueError,match='No verified'):a.aligned_segments(cuts,sources[:1])

def test_real_scratch_features():
    import numpy as np
    import studio_mv_alignment as a
    rng=np.random.default_rng(12);n=a.RATE*20
    y=np.zeros(n,np.float32)
    for hz in (90,230,510,1200,3000):
        amp=np.repeat(rng.uniform(.02,.2,201),a.RATE//10)[:n]
        y+=amp*np.sin(2*np.pi*hz*np.arange(n)/a.RATE)
    pos=73*a.HOP;q=y[pos:pos+160*a.HOP]
    match=a.align(a.features(y),a.features(q*.7+rng.normal(0,.003,len(q))))
    assert match and abs(match['offset']-pos/a.RATE)<.051

def test_visual_recurrence_and_clock_protection():
    import numpy as np
    import studio_mv_motifs as m
    assert m.descriptor(np.zeros((90,160,3),np.uint8)) is None
    rng=np.random.default_rng(42)
    a=np.zeros((90,160,3),np.uint8);a[20:70,15:55]=(50,110,240)
    b=np.zeros_like(a);b[15:75,105:145]=(230,70,40)
    da,db=m.descriptor(a),m.descriptor(b)
    assert da is not None and db is not None
    assert not m.find_recurrences([(i/2,da) for i in range(30)])
    rows=[(i/2,da if i<4 or i>=20 else db) for i in range(24)]
    pairs=m.find_recurrences(rows)
    assert pairs and pairs[0]['first']<2 and pairs[0]['repeat']>=10
    assert m.find_recurrences(rows,limit=0)==[]
    segments=[dict(source=0,start=0.,length=2.,hold=0.,performance='echo',flash=True),dict(source=0,start=4.,length=1.,hold=0.,performance='wide',flash=False)]
    assert m.protect_recurrences(segments,[dict(motifs=pairs)])==1
    assert segments[0]['performance']=='hold' and not segments[0]['flash'] and segments[0]['length']==2
    assert segments[1]['performance']=='wide'

def test_continuous_closing_shot_and_independent_emblem():
    import studio_mv_direction as d
    import studio_mv_emblem as e
    a={'cues':[{'time':x+.2,'strength':.95} for x in range(1,60)],'narrative_sections':[]}
    cuts=d.plan(a,60,d.resolve('ritual'),timing='narrative',ending_hold=14,ending='clean')
    assert cuts[-1]['start']==46 and cuts[-1]['end']==60 and cuts[-1]['closing_hold']
    assert len([x for x in cuts if x['closing_hold']])==1
    assert all(x['end']==y['start'] for x,y in zip(cuts,cuts[1:]))
    assert d.plan(a,12,d.resolve('ritual'),timing='narrative',ending_hold=14)[-1]['start']==8
    with pytest.raises(ValueError):d.plan(a,60,d.resolve('ritual'),timing='grid',ending_hold=14)
    events=e.schedule(a,cuts,60,30,e.config('card','overlay','card',ending_seconds=3))
    assert events[0]['frames']==36
    assert events[-1]['frames']==90 and events[-1]['at']==1710
    assert all(x['at']+x['frames']<=y['at'] for x,y in zip(events,events[1:]))
    with pytest.raises(ValueError):e.config(ending_seconds=100)
