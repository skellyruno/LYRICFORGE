import itertools
import random
from studio_take_optimizer import optimize


def oracle(groups):
    best=(0,0)
    for combination in itertools.product(*[[None,*v] for v in groups.values()]):
        chosen=[v for v in combination if v is not None]
        if any(a[1]==b[1] and a[2]<b[2]+b[3] and b[2]<a[2]+a[3] for a,b in itertools.combinations(chosen,2)):continue
        best=max(best,(sum(t[3] for t in chosen),sum(t[4] for t in chosen)))
    return best


def test_scarce_footage_trap():
    groups={1:[(1,'a',0,90,990),(2,'b',0,90,750)],2:[(1,'a',0,90,900)]}
    chosen,report=optimize(groups)
    assert chosen=={1:2,2:1} and report['optimal']
    assert report['covered_frames']==180 and report['greedy_frames']==90


def test_exhaustive_randomized_oracle():
    rng=random.Random(34)
    for _ in range(100):
        groups={k:[(i,rng.choice('abc'),rng.randrange(0,8)*15,n,rng.randrange(350,1031)) for i in range(1,rng.randrange(2,5))] for k,n in enumerate([rng.choice((30,45,60)) for _ in range(6)])}
        chosen,report=optimize(groups)
        assert report['optimal']
        assert (report['covered_frames'],report['quality_score'])==oracle(groups)
        assert (chosen,report)==optimize(groups)


def test_budget_and_large_component():
    groups={i:[(1,'same',0,30,999),(2,'same',i*30,30,500)] for i in range(1,101)}
    chosen,report=optimize(groups,budget=0)
    assert report['nodes']==0 and not report['optimal']
    assert len(chosen)==100 and report['covered_frames']==3000
    assert report['covered_frames']>=report['greedy_frames']


def test_independent_components_are_exact_even_on_large_board():
    groups={i:[(1,str(i),0,90,800)] for i in range(1000)}
    chosen,report=optimize(groups,budget=0)
    assert len(chosen)==1000 and report['optimal'] and report['components']==1000


def test_disjoint_conflict_clusters_prove_large_board():
    groups={}
    for i in range(30):
        groups[2*i+1]=[(1,'long-source',i*90,90,990),(2,'alternate',i*90,90,750)]
        groups[2*i+2]=[(1,'long-source',i*90,90,900)]
    selected,report=optimize(groups)
    assert report['components']==30 and report['optimal']
    assert report['covered_frames']==5400 and report['greedy_frames']==2700
    assert len(selected)==60 and report['nodes']<1000
