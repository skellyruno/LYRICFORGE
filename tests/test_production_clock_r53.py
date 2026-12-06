import itertools
import random
import subprocess
import numpy as np
import pytest
from studio_generated_quality import assess,measure,W,H
from studio_take_conflicts import components
from studio_music_shot_clock import boundary


def test_sparse_authored_picture_not_blank():
    black=np.zeros((24,H,W,3),np.uint8)
    assert measure(black) is None
    assert measure(np.full_like(black,127)) is None
    stage=black.copy()
    for i in range(len(stage)):
        stage[i,14:40,30+i//4:46+i//4]=[110,160,100]
    assert measure(stage)>=.35
    stage[:10]=0
    assert measure(stage) is None


def test_actual_short_video_review(tmp_path):
    for key,pattern in [('stage','color=c=black:s=320x180:r=30:d=0.8'),('empty','color=c=black:s=320x180:r=30:d=0.8')]:
        path=tmp_path/(key+'.mp4')
        args=['ffmpeg','-v','error','-f','lavfi','-i',pattern]
        if key=='stage':args+=['-vf','drawbox=x=110:y=30:w=100:h=110:color=green:t=fill']
        subprocess.run([*args,'-c:v','libx264','-threads','1',str(path)],check=True)
    assert assess(tmp_path/'stage.mp4',0,24)>=.35
    assert assess(tmp_path/'empty.mp4',0,24) is None
    assert assess(tmp_path/'stage.mp4',1,24) is None


def test_exact_conflict_components_randomized():
    rng=random.Random(53)
    for _ in range(100):
        groups={k:[(i,rng.choice('abc'),rng.randrange(20),rng.randrange(1,8),1) for i in range(3)] for k in range(12)}
        adjacency={k:{k} for k in groups}
        for a,b in itertools.combinations(groups,2):
            if any(x[1]==y[1] and x[2]<y[2]+y[3] and y[2]<x[2]+x[3] for x in groups[a] for y in groups[b]):
                adjacency[a].add(b);adjacency[b].add(a)
        expected=[];left=set(groups)
        while left:
            found={min(left)};seen=set()
            while found-seen:
                k=min(found-seen);seen.add(k);found.update(adjacency[k])
            expected.append(frozenset(found));left-=found
        assert set(map(frozenset,components(groups)))==set(expected)


def test_large_disjoint_source_ranges():
    groups={i:[(1,'same',i*90,90,500)] for i in range(1000)}
    assert len(components(groups))==1000


@pytest.mark.parametrize('total',[24,25,179,180,181,190,199,200,360,361,900,18000])
def test_music_shot_clock_with_long_lyric(total):
    p=0;lengths=[]
    lyrics=[{'start':0,'end':total,'text':'Long supplied phrase'}]
    while p<total:
        q=boundary(p,total,150,set(),lyrics)
        assert p<q<=total
        lengths.append(q-p);p=q
    assert sum(lengths)==total and all(24<=n<=180 for n in lengths),lengths


def test_short_tail_and_lyric_anchors():
    assert boundary(0,145,110,{100},[{'start':90,'end':100}])==100
    assert boundary(0,190,180,set(),[])==166
