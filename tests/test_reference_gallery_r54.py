import numpy as np
import pytest
from studio_reference_gallery import coverage


def test_multi_view_reference_evidence():
    refs=[{'id':'front','kind':'location'},{'id':'side','kind':'location'},
          {'id':'color','kind':'look'},{'id':'person','kind':'character'}]
    scores=np.array([[.98,.38,.97,1.],[.34,.96,.97,1.],[.32,.94,.97,1.]])
    assert coverage(scores,refs)==[{'kind':'location','reference_count':2,'median':.96,'minimum':.94,
                                  'sample_matches':['front','side','side']}]
    assert coverage(scores[:,:1],refs[:1])==[]
    assert coverage(scores[:,2:],refs[2:])==[]
    with pytest.raises(ValueError):coverage(np.array([[float('nan')]]),refs[:1])


def test_mismatch_remains_visible():
    refs=[{'id':'front','kind':'prop'},{'id':'side','kind':'prop'}]
    rows=coverage([[1.,.3],[.2,.1],[.3,1.]],refs)
    assert rows[0]['median']==1. and rows[0]['minimum']==.2
