import cv2, numpy as np, pytest
from studio_planar_track import track
from studio_tracked_graphic import write_frames, validate, config


def footage(path,mode='perspective',cut=False):
    rng=np.random.default_rng(12); W,H=640,360
    base=np.full((H,W,3),35,np.uint8)
    for i in range(450):
        x,y=rng.integers(100,480),rng.integers(75,275)
        cv2.circle(base,(int(x),int(y)),int(rng.integers(2,6)),tuple(map(int,rng.integers(60,250,3))),-1)
    writer=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*'mp4v'),30,(W,H));assert writer.isOpened()
    for i in range(60):
        t=i/59
        M=np.array([[1, .05*t if mode=='perspective' else 0, 26*t],[0,1,10*t],[.00015*t if mode=='perspective' else 0,0,1.]])
        frame=cv2.warpPerspective(base,M,(W,H))
        if cut and i>=30:frame[:]=0
        writer.write(frame)
    writer.release();return M

@pytest.mark.parametrize('mode',['similarity','perspective'])
def test_motion(tmp_path,mode):
    path=tmp_path/'base.mp4';M=footage(path,mode);region=[.16,.20,.58,.56];result=track(path,0,2,region,mode=mode)
    mat=np.array(result['frames'][-1]['matrix']);mat=np.vstack([mat,[0,0,1]]) if mat.shape==(2,3) else mat
    P=np.array([.4,.4,1]);actual=mat@P;expected=M@np.array([256,144,1]);expected=expected[:2]/expected[2]/[640,360]
    assert np.linalg.norm((actual[:2]/actual[2]-expected)*[640,360])<2
    layer=dict(at=0,length=60,region=region,style='outline',aspect='landscape',mode=mode,text='SKELL MOTION')
    report=write_frames(path,tmp_path/'frames',layer,640,360);assert report['frames']==60
    first=cv2.imread(str(tmp_path/'frames/0000.png'),-1);last=cv2.imread(str(tmp_path/'frames/0059.png'),-1)
    assert first.shape==(360,640,4) and last[:,:,3].sum()>0 and not np.array_equal(first,last)

def test_cut(tmp_path):
    path=tmp_path/'cut.mp4';footage(path,cut=True)
    with pytest.raises(ValueError):track(path,0,2,[.16,.20,.58,.56],mode='perspective')

def test_validation():
    layer=dict(at=15,length=30,region=[.1,.1,.3,.3]);state={'base':{'pieces':[{'length':30},{'length':60}]},'layers':[]}
    with pytest.raises(ValueError,match='cut'):validate(state,layer)
    layer['at']=30;validate(state,layer)
    state['layers']=[{'kind':'visual','at':35,'length':5}]
    with pytest.raises(ValueError,match='overlapping'):validate(state,layer)
    with pytest.raises(ValueError):config({'region':[0,0,float('nan'),.3]})
