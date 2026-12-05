"""Exact interval-conflict components for bounded whole-film take search."""
from collections import defaultdict


def components(groups):
    parent={k:k for k in groups}
    by_source=defaultdict(list)
    def root(k):
        while parent[k]!=k:
            parent[k]=parent[parent[k]];k=parent[k]
        return k
    for k,options in groups.items():
        for _,source,start,length,_ in options:
            by_source[source].append((start,start+length,k))
    # The interval with the greatest end connects the entire currently
    # overlapping cluster. Disjoint/touching intervals need no shared search.
    for intervals in by_source.values():
        end=None;owner=None
        for lo,hi,k in sorted(intervals):
            if end is not None and lo<end:
                parent[root(k)]=root(owner)
            if end is None or hi>end:
                end=hi;owner=k
    out=defaultdict(list)
    for k in groups:out[root(k)].append(k)
    return list(out.values())
