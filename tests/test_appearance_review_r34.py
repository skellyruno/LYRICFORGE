import os
import numpy as np
import pytest
from studio_appearance_review import review


def test_disabled_and_character_exclusion(monkeypatch):
    monkeypatch.delenv('SKELLYMOTION_OBJECT_MODELS',raising=False)
    x=np.zeros((80,120,3),np.uint8)
    assert review([({'kind':'character'},x)],[])['status']=='no_eligible_references'
    assert review([({'kind':'location'},x)],[])['status']=='not_configured'
    assert review([({'kind':'prop'},x)],[(1,[x]*3)],model_root='/missing-local-model')['status']=='unavailable'


@pytest.mark.skipif(not os.environ.get('SKELLYMOTION_OBJECT_MODELS'),reason='optional pinned model not installed')
def test_real_neural_appearance_evidence():
    import cv2 as cv
    a=np.full((180,240,3),127,np.uint8);cv.circle(a,(120,75),46,(200,20,15),-1);cv.rectangle(a,(95,120),(145,170),(30,220,20),-1)
    b=np.full_like(a,127);cv.rectangle(b,(20,20),(220,160),(20,35,200),-1);cv.line(b,(20,20),(220,160),(255,255,255),10)
    c=np.roll(a,5,axis=1)
    refs=[({'id':'set','name':'Fictional set','kind':'location'},a),({'kind':'character'},b)]
    r=review(refs,[(1,[a,c,a]),(2,[b,b,b])]);assert r['status']=='sampled' and r['samples_per_take']==3
    x,y=(t['references'][0] for t in r['takes']);assert x['median']>.999 and x['minimum']>y['median']
    assert all(len(t['references'])==1 for t in r['takes'])


def test_cancel_propagates(monkeypatch):
    def cancel():raise RuntimeError('Cancelled')
    x=np.zeros((80,120,3),np.uint8)
    with pytest.raises(RuntimeError,match='Cancelled'):
        review([({'kind':'look'},x)],[(1,[x]*3)],model_root='/missing',cancel=cancel)
