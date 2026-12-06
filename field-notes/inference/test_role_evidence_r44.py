import numpy as np
import studio_mv_role_evidence as e
import studio_mv_rural as rural


def test_role_evidence_rejects_dark_and_uncertainty():
    frame=np.indices((180,320)).sum(0)%160+40;frame=np.repeat(frame[:,:,None],3,axis=2).astype('uint8')
    blank=np.zeros((180,320),np.float32);person=blank.copy();person[30:140,100:200]=.95
    assert e.classify(frame,person)=='person_candidate'
    assert e.classify(frame,blank)=='not_detected'
    assert e.classify(np.zeros_like(frame),person)=='uncertain'
    assert e.classify(frame,person*.5)=='uncertain'
    assert e.summarize(['person_candidate']*4+['uncertain'])['source_role']=='person_candidate'
    assert e.summarize(['not_detected']*2+['uncertain']*8)['source_role']=='unknown'
    assert e.summarize(['not_detected']*4+['person_candidate']*4)['source_role']=='unknown'


def test_source_rank_uses_neural_evidence_without_claiming_identity():
    source=lambda k:{'rural_palette':['red']*8,'rural_role_evidence':{'source_role':k}}
    assert rural.source_rank(source('person_candidate'),'performance')<rural.source_rank(source('not_detected'),'performance')
    assert rural.source_rank(source('not_detected'),'establish')<rural.source_rank(source('person_candidate'),'establish')
    assert rural.source_rank(source('person_candidate'),'contrast')==rural.source_rank(source('not_detected'),'contrast')
