"""Advisory multi-view matching of explicitly assigned non-identity references."""
import numpy as np


def coverage(scores, refs):
    scores=np.asarray(scores,dtype=np.float32)
    if scores.ndim!=2 or scores.shape[1]!=len(refs) or not len(scores) or not np.isfinite(scores).all():
        raise ValueError('Invalid reference gallery scores')
    rows=[]
    for kind in ('location','look','prop'):
        ids=[i for i,r in enumerate(refs) if r['kind']==kind]
        if len(ids)<2:continue
        local=np.clip(scores[:,ids],-1.,1.)
        choices=np.argmax(local,axis=1);best=np.max(local,axis=1)
        rows.append({'kind':kind,'reference_count':len(ids),'median':round(float(np.median(best)),4),
                     'minimum':round(float(best.min()),4),
                     'sample_matches':[refs[ids[int(i)]]['id'] for i in choices]})
    return rows
