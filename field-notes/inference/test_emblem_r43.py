import subprocess
import numpy as np
from PIL import Image,ImageDraw
import studio_mv_emblem as e


def test_material_transition_render(tmp_path):
    mark=Image.new('RGBA',(100,100));draw=ImageDraw.Draw(mark);draw.polygon([(50,4),(96,38),(78,94),(22,94),(4,38)],fill=(220,220,220,255));draw.ellipse((35,30,65,60),fill=(0,0,0,0));src=tmp_path/'mark.png';mark.save(src)
    settings=e.config('card','off','card','chrome_crimson','large')
    events=e.schedule({},[],4,30,settings);assert [(v['ink'],v['finish_ink']) for v in events]==[('chrome','white'),('chrome','red')]
    images=e.artwork(src,tmp_path,320,180,settings)
    assert {'chrome:card','white:card','red:card','black'}<=set(images)
    a=np.asarray(Image.open(images['chrome:reveal']));b=np.asarray(Image.open(images['red:reveal']));assert np.array_equal(a[:,:,3],b[:,:,3]) and np.std(a[:,:,1][a[:,:,3]>250])>10
    multi=e.artwork([src,src],tmp_path,320,180,settings);assert '1:red:card' in multi
    args=['ffmpeg','-v','error','-nostdin','-filter_complex_threads','1','-f','lavfi','-i','color=0x18283b:s=320x180:r=30:d=4'];parts=[]
    last=e.graph(args,parts,'0:v',events,images,30,1);out=tmp_path/'actual-emblem.mp4'
    subprocess.run(args+['-filter_complex',';'.join(parts),'-map',f'[{last}]','-frames:v','120','-c:v','libx264','-threads','1','-pix_fmt','yuv420p',str(out)],check=True,timeout=60)
    raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(out),'-f','rawvideo','-pix_fmt','rgb24','-threads','1','-']);f=np.frombuffer(raw,np.uint8).reshape(-1,180,320,3);assert len(f)==120
    # At closing, neutral metallic becomes deep red; alpha hole stays black.
    start,end=f[86],f[117];assert abs(int(start[104,160,0])-int(start[104,160,1]))<30
    assert int(end[104,160,0])-int(end[104,160,1])>80
    assert end[90,160].max()<24
