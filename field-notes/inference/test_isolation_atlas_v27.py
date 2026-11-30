import cv2 as cv
import numpy as np
import pytest
from test_object_matte_v26 import picture,encoder,Memory
from studio_mv_object_matte import PatchObjectMatte
from studio_mv_isolation_atlas import export_isolation_atlas
from studio_mv_sprite_atlas import atlas_frames


def test_isolation_atlas_roundtrip(tmp_path):
    a,m=picture();matte=PatchObjectMatte(encoder(),224);matte.fit([(a,m)])
    frames=[picture(i)[0] for i in range(8)];output=tmp_path/'atlas.png'
    result=export_isolation_atlas(frames,matte,memory=Memory(),object_name='puppet',output=output)
    assert result['frames']==8 and result['fps']==24
    folder=tmp_path/'sprites';folder.mkdir()
    files,reg=atlas_frames(output,result['columns'],result['rows'],8,folder=folder)
    assert reg==result['registration'] and len(files)==8
    first,last=[cv.imread(p,-1) for p in [files[0],files[-1]]]
    assert np.where(last[:,:,3]>127)[1].mean()>np.where(first[:,:,3]>127)[1].mean()+5
    assert np.all(first[first[:,:,3]==0,:3]==0)
    before=output.read_bytes()
    with pytest.raises(ValueError,match='recognition rejected'):export_isolation_atlas(frames,matte,memory=Memory(True),object_name='puppet',output=output)
    assert output.read_bytes()==before
    with pytest.raises(ValueError,match='rectangular'):export_isolation_atlas([a]*13,matte,memory=Memory(),object_name='puppet',output=output)
    assert output.read_bytes()==before
    def cancel():raise RuntimeError('Cancelled')
    with pytest.raises(RuntimeError,match='Cancelled'):export_isolation_atlas(frames,matte,memory=Memory(),object_name='puppet',output=output,cancel=cancel)
    assert output.read_bytes()==before


def test_isolation_atlas_fractional_audio_editor(tmp_path):
    import json,subprocess
    from fastapi.testclient import TestClient
    from test_scene_editor_v23 import setup_app
    from studio_mv_scene_editor import DEFAULT
    from studio_mv_scene_render import render_recipe
    source=tmp_path/'source.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=gray:size=320x180:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','2','-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-c:a','aac',str(source)],check=True,timeout=30)
    class DepthFixture:
        def infer(self,frame):
            h,w=frame.shape[:2];d=np.full((h,w),.4,np.float32);d[:h//6]=.1;d[h//3:3*h//4,w//2:5*w//8]=.9;return d
    def real(recipe,dest,**kw):return render_recipe(recipe,dest,depth_factory=DepthFixture,**kw)
    a,m=picture();matte=PatchObjectMatte(encoder(),224);matte.fit([(a,m)])
    atlas=tmp_path/'atlas.png';r=export_isolation_atlas([picture(i//2)[0] for i in range(16)],matte,memory=Memory(),object_name='puppet',output=atlas)
    app,jobs,errors=setup_app(tmp_path,real);c=TestClient(app);u='/api/projects/test/scene-shot';before=source.read_bytes()
    a=c.post(u+'/asset',files={'file':('atlas.png',atlas.read_bytes(),'image/png')});assert a.status_code==200,a.text
    s={**DEFAULT,'asset':a.json()['asset'],'frames':16,'columns':r['columns'],'rows':r['rows']}
    assert c.post(u+'/edit',json={'revision':0,'op':'save','scene':s}).status_code==200
    result=c.post(u+'/render',json={'revision':1,'quality':'native'});assert result.status_code==200,result.text
    job=jobs[result.json()['job_id']];assert job['status']=='done',errors
    out=tmp_path/'participant-shots'/(result.json()['job_id']+'.mp4')
    streams=json.loads(subprocess.run(['ffprobe','-v','error','-count_frames','-show_streams','-of','json',str(out)],capture_output=True,check=True,timeout=30).stdout)['streams']
    video=next(s for s in streams if s['codec_type']=='video');audio=next(s for s in streams if s['codec_type']=='audio')
    assert int(video['nb_read_frames'])==16 and abs(float(audio['duration'])-16/24)<.024
    assert source.read_bytes()==before
