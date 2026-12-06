"""Scene compositor and full tracking budget regression tests."""
import cv2,numpy as np,pytest,subprocess,time,json
from pathlib import Path
from studio_planar_track import track
import studio_tracked_graphic as graphic
from studio_scene_composite import composite
import studio_sequence as seq
import studio_sequence_render as renderer

def texture(w=320,h=180):
    rng=np.random.default_rng(42);im=np.full((h,w,3),90,np.uint8)
    for i in range(550):
        x,y=rng.integers(12,w-12),rng.integers(12,h-12)
        cv2.circle(im,(int(x),int(y)),int(rng.integers(1,4)),tuple(map(int,rng.integers(45,220,3))),-1)
    return im

def test_matte_and_light():
    ref=texture();canvas=np.zeros((180,320,4),np.uint8)
    canvas[45:135,60:260]=(220,220,220,220)
    light=np.clip(ref.astype(float)*.72+8,0,255).astype(np.uint8)
    out,pixels=composite(ref,light,canvas,np.eye(3))
    assert np.mean(out[50:130,65:255,3])>200
    assert out[90,100,:3].mean()<220
    occluded=light.copy();occluded[60:120,130:190]=(10,240,10)
    matte,pixels=composite(ref,occluded,canvas,np.eye(3))
    assert matte[70:110,140:180,3].mean()<10 and matte[70:110,80:110,3].mean()>190
    assert pixels>1000
    assert matte[70:110,80:110,3].mean()>210  # Avoid erasing intact surface pixels.
    # Actual compositor output comparison (controlled synthetic scene).
    def blend(bg,fg):
        a=fg[:,:,3:4].astype(np.float32)/255
        return np.rint(bg*(1-a)+fg[:,:,:3]*a).astype(np.uint8)
    proof=np.hstack([occluded,blend(occluded,canvas),blend(occluded,matte)])
    assert cv2.imwrite('scene-matte-comparison.png',proof)

def write_video(path,frames,occlusion=None,cut=False):
    im=texture();h,w=im.shape[:2]
    v=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*'mp4v'),30,(w,h));assert v.isOpened()
    for i in range(frames):
        a=2*np.sin(i*.025);b=1.5*np.cos(i*.019)-1.5
        frame=cv2.warpAffine(im,np.float32([[1,0,a],[0,1,b]]),(w,h),borderMode=cv2.BORDER_REFLECT)
        if occlusion and occlusion[0]<=i<occlusion[1]:frame[:]=(24,24,24)
        if cut and i>=frames//2:frame[:]=(15,15,15)
        v.write(frame)
    v.release()

def test_brief_recovery_and_reject_cut(tmp_path):
    path=tmp_path/'brief.mp4';write_video(path,60,(20,26))
    r=track(path,0,2,[.12,.12,.76,.76],recover=True)
    assert r['hidden_frames']>=6 and r['reacquisitions']>=1 and r['frames'][-1]['visible']
    assert not r['frames'][22]['visible']
    with pytest.raises(ValueError):track(path,0,2,[.12,.12,.76,.76])
    layer=dict(at=0,length=60,region=[.12,.12,.76,.76],style='scene',mode='similarity',aspect='landscape',text='SKELL')
    report=graphic.write_frames(path,tmp_path/'frames',layer,320,180)
    assert report['hidden_frames']>=6
    hidden=cv2.imread(str(tmp_path/'frames/0022.png'),-1);last=cv2.imread(str(tmp_path/'frames/0059.png'),-1)
    assert hidden[:,:,3].max()==0 and last[:,:,3].max()>0
    bad=tmp_path/'bad.mp4';write_video(bad,60,cut=True)
    with pytest.raises(ValueError):track(bad,0,2,[.12,.12,.76,.76],recover=True)

def test_full_budget_render(tmp_path):
    start=time.monotonic();raw=tmp_path/'raw.mp4';write_video(raw,900)
    source=tmp_path/'source.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(raw),'-f','lavfi','-i','sine=frequency=220:sample_rate=48000:duration=30','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-t','30','-threads','2',str(source)],check=True)
    assets={'source':dict(path=source,duration=30.,has_video=True,has_audio=True)}
    s=seq.initial(assets)
    for i in range(8):
        # 900+7*128 = 1796 of 1800 permitted frame-layers.
        row=dict(id='layer-'+str(i),kind='tracked',at=0,length=900 if i==0 else 128,region=[.12,.12,.76,.76],style='scene' if i==0 else 'outline',mode='similarity',aspect='landscape',text='SKELL '+str(i))
        s=seq.apply(s,{'op':'put','layer':row},assets)
    out=tmp_path/'full.mp4';result=renderer.render(s,assets,out,width=320,height=180)
    assert result['review']['frames']==900 and result['review']['av_delta_ms']<=1
    assert len(result['tracking'])==8 and sum(r['frames'] for r in result['tracking'])==1796
    assert result['tracking'][0]['frames']==900 and result['tracking'][0]['hidden_frames']==0
    Path('scene-stress-report.json').write_text(json.dumps({'seconds':time.monotonic()-start,'resolution':[320,180],'result':result},indent=2))
    # Inspectable exported evidence, not a mockup.
    subprocess.run(['ffmpeg','-v','error','-y','-ss','2','-i',str(out),'-frames:v','1','scene-stress-frame.jpg'],check=True)
