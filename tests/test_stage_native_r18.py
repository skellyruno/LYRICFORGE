"""Real native editable-stage render, legacy compatibility and immutable registry."""
import copy,json,os,struct,subprocess,shutil
from pathlib import Path
import numpy as np
import pytest
from PIL import Image
import studio_stage_scene as stage
import studio_scene_kit as kit
import studio_scene_assets as registry

def scene(seconds=1.,fps=24):
    return {'schema':3,'template':'stage','frames':round(seconds*fps),'fps':fps,'stage':{
      'version':1,'duration':seconds,'camera':{'yaw':24,'pitch':17,'distance':6.8,'fov':42,'orbit':70,'tx':0,'ty':1,'tz':0},
      'light':{'azimuth':35,'elevation':52,'power':4,'ambient':.8},
      'objects':[{'name':'Bronze sphere','shape':'sphere','x':-1.05,'y':.82,'z':0,'size':.82,'rotation':0,'spin':0,'color':'#b58a50','metal':.88,'rough':.25},
      {'name':'Steel block','shape':'box','x':1.05,'y':.75,'z':0,'size':.75,'rotation':25,'spin':90,'color':'#748896','metal':.76,'rough':.32}]}}

BACKEND=os.environ.get('SCENE_BACKEND')
pytestmark=pytest.mark.skipif(not BACKEND,reason='Native scene renderer exercised in dedicated cinematic CI')
def test_payload_and_bounds():
    s=scene();assert stage.supported(BACKEND) and kit.validate(s)==s
    assert len(stage.payload(s))==24*109*4
    a,b=stage.frame_values(s,0),stage.frame_values(s,23)
    assert a[:3]!=b[:3] and a[13:45]==b[13:45] and a[77:]!=b[77:]
    assert a[12]==2
    for change in ('extra','nan','count','clock','shape','bool'):
        bad=copy.deepcopy(s)
        if change=='extra':bad['stage']['objects'][0]['shader']='arbitrary'
        if change=='nan':bad['stage']['light']['power']=float('nan')
        if change=='count':bad['stage']['objects']*=5
        if change=='clock':bad['frames']=25
        if change=='shape':bad['stage']['objects'][0]['shape']='mesh'
        if change=='bool':bad['stage']['objects'][0]['metal']=True
        with pytest.raises(ValueError):kit.validate(bad)
    with pytest.raises(ValueError):kit.render_size(scene(20),'2160p')

def test_native_uhd_and_registry(tmp_path):
    s=scene();out=tmp_path/'stage.mp4';progress=[]
    kit.render(s,out,backend=BACKEND,width=3840,height=2160,progress=progress.append)
    assert progress[-1]==24 and progress==sorted(set(progress))
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out)]))['streams'][0]
    assert (info['width'],info['height'],int(info['nb_frames']))==(3840,2160,24)
    def decode(at):
        return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-ss',str(at),'-i',str(out),'-frames:v','1','-vf','scale=640:360','-f','rawvideo','-pix_fmt','rgb24','-']),dtype=np.uint8).reshape(360,640,3)
    a,b=decode(0),decode(.8);assert a.std()>4 and np.abs(a.astype(float)-b).mean()>1
    ident=registry.publish(tmp_path,s,out,3840,2160)
    assert registry.assets(tmp_path)[ident]['scene_settings']==s
    with pytest.raises(FileExistsError):registry.publish(tmp_path,s,out,3840,2160)
    changed=copy.deepcopy(s);changed['stage']['objects'][0]['rough']=.8
    assert kit.scene_id(changed,3840,2160)!=ident
    if os.getenv('SCENE_PROOF_DIR'):
        dest=Path(os.environ['SCENE_PROOF_DIR']);dest.mkdir(exist_ok=True)
        shutil.copyfile(out,dest/'r18-stage-native-uhd.mp4')
        Image.fromarray(b).save(dest/'r18-stage-uhd-review.png')
    with registry.assets(tmp_path)[ident]['path'].open('ab') as f:f.write(b'x')
    with pytest.raises(ValueError):registry.assets(tmp_path)

def test_stage_protocol_malformed_payload():
    cmd=[BACKEND,str(kit.ROOT/'stage.frag'),'320','180','1','stage-v1']
    values=stage.frame_values(scene(),0);good=struct.pack('=109f',*values)
    for data,err in [(good[:-1],b'Truncated animation payload'),(good+b'x',b'Animation payload/output mismatch')]:
        p=subprocess.run(cmd,input=data,capture_output=True,timeout=25)
        assert p.returncode!=0 and err in p.stderr
    values[12]=9
    p=subprocess.run(cmd,input=struct.pack('=109f',*values),capture_output=True,timeout=25)
    assert p.returncode!=0 and b'Invalid stage object count' in p.stderr

def test_cancel_does_not_publish(tmp_path):
    def cancel():raise RuntimeError('Cancelled test')
    with pytest.raises(RuntimeError,match='Cancelled test'):
        kit.render(scene(),tmp_path/'cancel.mp4',backend=BACKEND,width=640,height=360,cancel=cancel)
    assert not (tmp_path/'cancel.mp4').exists() and not registry.assets(tmp_path) and not list(tmp_path.glob('.scene-*'))
