import hashlib, os, subprocess
import cv2 as cv
import numpy as np
import pytest
from PIL import Image,ImageDraw
from studio_mv_scene_editor import DEFAULT,validate as validate_scene
from studio_mv_live_participant import artworks,clock,config,render,validate
from studio_mv_participant import Participant

class Depth:
    def infer(self,frame):
        h,w=frame.shape[:2];d=np.full((h,w),.4,np.float32);d[:h//5]=.1;d[h//4:h//2,w*3//4:]=.9;return d

def put(root,im):
    folder=root/'participant-shots';folder.mkdir(exist_ok=True)
    p=folder/'temp.png';im.save(p);name=hashlib.sha256(p.read_bytes()).hexdigest()+'.png';p.rename(folder/name);return name

def test_long_live_clock_and_render(tmp_path):
    root=tmp_path;source=root/'base.mp4';subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=gray:size=320x180:rate=30','-t','13','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',str(source)],check=True,timeout=30)
    still=Image.new('RGBA',(32,48));ImageDraw.Draw(still).rectangle((8,5,24,43),fill=(240,55,20,255));name=put(root,still)
    atlas=Image.new('RGBA',(12*32,10*48));d=ImageDraw.Draw(atlas)
    for i in range(120):
        x=i%12*32;y=i//12*48;dx=i%5;d.rectangle((x+5+dx,y+5,x+21+dx,y+43),fill=(240,55,20,255))
    animated=put(root,atlas);assets={'source':{'duration':13},**artworks(root)}
    for art,n,c,r,count in [(name,288,1,1,360),(animated,120,12,10,150)]:
        scene={**DEFAULT,'asset':art,'frames':n,'columns':c,'rows':r,'shadow':0,'light':0,'x':.35,'end_x':.4,'y':.8,'end_y':.8,'anchor_x':.2,'anchor_y':.8}
        layer={'id':'live','kind':'participant','at':0,'length':count,**config({'scene':scene})};state={'base':{'pieces':[{'asset':'source','start':0,'length':390}]},'layers':[layer],'transitions':[]}
        assert clock(scene)==(0,count);assert validate(state,layer,assets)==scene
        output=root/f'long-{n}.mp4';report=render(source,layer,assets,output,320,180,depth_factory=Depth);assert report['frames']==count
        probe=subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-count_frames','-show_entries','stream=nb_read_frames','-of','csv=p=0',str(output)]);assert int(probe)==count
    with pytest.raises(ValueError):clock({**scene,'frames':124})
    with pytest.raises(ValueError):clock({**scene,'frames':292,'columns':1,'rows':1})
    old=dict(scene);old.pop('contact');old.pop('exposure');assert validate_scene(old,root/'participant-shots',13)['contact']==0

def test_contact_lock_and_default():
    frame=np.full((180,320,3),90,np.uint8);depth=Depth().infer(frame);asset=np.zeros((100,50,4),np.uint8);asset[8:79,12:38]=[20,55,240,255]
    def bottom(lock):
        out,metrics=Participant().render(frame,depth,asset,(.4,.8,.5),(.25,.8),shadow=0,light=0,registration=[0,0,50,100],contact_lock=lock)
        return np.where(out[:,:,2]>200)[0].max(),metrics
    old,a=bottom(False);new,b=bottom(True);assert a['contact_offset_px']==0 and 17<=b['contact_offset_px']<=20
    assert new-old==b['contact_offset_px'] and abs(new-144)<=2
    asset[60:,:,:]=0
    with pytest.raises(ValueError,match='quarter'):Participant().render(frame,depth,asset,(.4,.8,.5),(.25,.8),registration=[0,0,50,100],contact_lock=True)


def test_lettering_actual_track(tmp_path):
    from studio_tracked_graphic import config,write_frames
    source=tmp_path/'plate.mp4';folder=tmp_path/'lettering'
    rng=np.random.default_rng(30);im=rng.integers(30,180,(180,320,3),np.uint8);im=cv.GaussianBlur(im,(3,3),0)
    writer=cv.VideoWriter(str(source),cv.VideoWriter_fourcc(*'mp4v'),30,(320,180))
    assert writer.isOpened()
    for i in range(30):writer.write(cv.warpAffine(im,np.float32([[1,0,i*.15],[0,1,0]]),(320,180),borderMode=cv.BORDER_REFLECT))
    writer.release();layer={'id':'title','kind':'tracked','at':0,'length':30,'style':'lettering','mode':'perspective','region':[.2,.2,.6,.6],'text':'SKELL','aspect':'landscape'}
    with pytest.raises(ValueError,match='surface'):config({**layer,'mode':'pose'})
    report=write_frames(source,folder,layer,320,180);assert report['frames']==30
    def alpha(i):return cv.imread(str(folder/f'{i:04d}.png'),-1)[:,:,3]
    assert alpha(0).max()==alpha(29).max()==0 and alpha(15).sum()>alpha(3).sum()>0


def test_narrative_phrase_safe_fallback():
    from studio_mv_narrative import plan
    from studio_mv_direction import resolve
    profile=resolve('original');plain=plan({},30.,profile)
    row=next(r for r in plain if r['section']=='body' and r['reason']!='section_boundary')
    cut=row['end'];phrase={'start':cut-.25,'time':cut+.25,'strength':.95}
    updated=plan({'vocal_phrases':[phrase]},30.,profile)
    assert updated[0]['start']==0 and updated[-1]['end']==30
    assert all(a['end']==b['start'] for a,b in zip(updated,updated[1:]))
    assert not any(phrase['start']<r['end']<phrase['time'] for r in updated)


def test_live_foreground_overlap_policy(tmp_path):
    from test_live_participant_v29 import fixture
    state,layer,assets=fixture(tmp_path)
    title={'id':'label','kind':'tracked','at':10,'length':10,'style':'title'}
    state['layers'].append(title);assert validate(state,layer,assets)==layer['scene']
    for style in ('decal','scene','behind','subject','lettering'):
        state['layers'][-1]={**title,'style':style}
        with pytest.raises(ValueError,match='overlap'):validate(state,layer,assets)
