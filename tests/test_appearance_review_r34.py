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
    assert r['sample_statistics']=={'requested':7,'encoded':3,'reused':4}
    assert r['takes'][1]['temporal']['minimum']>.999


def test_cancel_propagates(monkeypatch):
    def cancel():raise RuntimeError('Cancelled')
    x=np.zeros((80,120,3),np.uint8)
    with pytest.raises(RuntimeError,match='Cancelled'):
        review([({'kind':'look'},x)],[(1,[x]*3)],model_root='/missing',cancel=cancel)


@pytest.mark.skipif(not os.environ.get('SKELLYMOTION_OBJECT_MODELS'),reason='optional pinned model not installed')
def test_decoded_video_appearance_evidence(tmp_path):
    import subprocess
    from studio_take_comparison import decode
    paths=[tmp_path/'moving.mp4',tmp_path/'other.mp4']
    for path,pattern in zip(paths,('testsrc2=s=240x136:r=30:d=2','color=c=blue:s=240x136:r=30:d=2')):
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',pattern,'-c:v','libx264','-threads','1',str(path)],check=True,timeout=30)
    a,b=[decode(path,0,60) for path in paths]
    ref={'id':'set','name':'Fictional set','kind':'location'}
    r=review([(ref,a[0])],[(1,[a[0],a[0],a[0]]),(2,[b[0],b[0],b[0]]),(3,[a[0],a[5],a[-1]])])
    assert r['status']=='sampled' and r['sample_statistics']['reused']>=5
    assert r['takes'][0]['references'][0]['median']>.999
    assert r['takes'][1]['references'][0]['median']<r['takes'][0]['references'][0]['median']
    assert len(r['takes'][2]['temporal']['adjacent_cosine'])==2


@pytest.mark.skipif(not os.environ.get('SKELLYMOTION_OBJECT_MODELS'),reason='optional pinned model not installed')
def test_neural_gallery_keeps_multiple_authored_views():
    import cv2 as cv
    a=np.full((180,240,3),40,np.uint8);cv.circle(a,(80,80),40,(220,160,50),-1)
    b=np.full_like(a,40);cv.rectangle(b,(140,30),(210,150),(80,190,100),-1)
    refs=[({'id':'front','kind':'prop','name':'Authored front'},a),({'id':'side','kind':'prop','name':'Authored side'},b)]
    r=review(refs,[(1,[a,b,a])])
    assert r['status']=='sampled'
    g=r['takes'][0]['gallery'][0]
    assert g['sample_matches']==['front','side','front'] and g['minimum']>.999
    assert r['sample_statistics']=={'requested':5,'encoded':2,'reused':3}
