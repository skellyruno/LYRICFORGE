"""Bounded deterministic selection over measured, nonoverlapping take ranges.
Objective: maximize covered frames, then summed integer quality/reference scores.
No identity inference, changes to the board, or new dependencies.
"""
from collections import defaultdict

MAX_NODES=40000
MAX_COMPONENT=24


def optimize(groups, *, budget=MAX_NODES):
    # Each option: (take id, canonical source, start, length, integer score).
    if type(budget) is not int or not 0<=budget<=MAX_NODES:
        raise ValueError('Invalid optimizer budget')
    groups={k:sorted(v,key=lambda x:(-x[4],x[0])) for k,v in groups.items() if v}
    parent={k:k for k in groups};owners={}
    def root(k):
        while parent[k]!=k:
            parent[k]=parent[parent[k]];k=parent[k]
        return k
    for k,options in groups.items():
        for _,source,*_ in options:
            other=owners.setdefault(source,k);parent[root(k)]=root(other)
    components=defaultdict(list)
    for k in groups:components[root(k)].append(k)
    answer={};nodes=0;exact=True;objective=[0,0];baseline=[0,0]
    def feasible(option,used):
        _,source,a,n,_=option
        return all(a+n<=lo or a>=hi for lo,hi in used[source])
    def add(option,used):
        _,source,a,n,_=option;used[source].append((a,a+n))
    def remove(option,used):used[option[1]].pop()
    def greedy(order):
        selected={};used=defaultdict(list);frames=score=0
        for k in order:
            t=next((x for x in groups[k] if feasible(x,used)),None)
            if t is not None:
                selected[k]=t;add(t,used);frames+=t[3];score+=t[4]
        return (frames,score),selected
    for keys in sorted(components.values(),key=min):
        chronological=sorted(keys)
        scarce=sorted(keys,key=lambda k:(len(groups[k]),-groups[k][0][3],k))
        base,chosen=greedy(chronological);best=base
        baseline[0]+=base[0];baseline[1]+=base[1]
        other,alt=greedy(scarce)
        if other>best:best,chosen=other,alt
        complete=False
        if len(keys)<=MAX_COMPONENT and nodes<budget:
            order=scarce;remaining=[(0,0)]*(len(order)+1)
            for i in range(len(order)-1,-1,-1):
                opts=groups[order[i]];a,b=remaining[i+1]
                remaining[i]=(a+max(x[3] for x in opts),b+max(x[4] for x in opts))
            used=defaultdict(list);trial={}
            def visit(i,frames,score):
                nonlocal nodes,best,chosen
                a,b=remaining[i]
                if (frames+a,score+b)<=best:return True
                if nodes>=budget:return False
                nodes+=1
                if i==len(order):
                    best=(frames,score);chosen=dict(trial);return True
                k=order[i]
                for t in groups[k]:
                    if not feasible(t,used):continue
                    trial[k]=t;add(t,used)
                    done=visit(i+1,frames+t[3],score+t[4])
                    remove(t,used);del trial[k]
                    if not done:return False
                return visit(i+1,frames,score)
            complete=visit(0,0,0)
        # Even an oversized component is proven if every independent upper bound is met.
        upper=(sum(max(t[3] for t in groups[k]) for k in keys),sum(max(t[4] for t in groups[k]) for k in keys))
        exact=exact and (complete or best==upper)
        answer.update((k,t[0]) for k,t in chosen.items());objective[0]+=best[0];objective[1]+=best[1]
    return answer,{'optimal':exact,'nodes':nodes,'components':len(components),'covered_frames':objective[0],
                   'quality_score':objective[1],'greedy_frames':baseline[0],'greedy_quality_score':baseline[1]}
