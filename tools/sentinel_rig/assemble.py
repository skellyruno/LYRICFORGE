"""Use the existing Skell Motion Sequence renderer to finish the rig film."""
from pathlib import Path
import json,subprocess,wave
import numpy as np
import studio_sequence as seq
import studio_sequence_render as renderer
import studio_sequence_deep_review as deep
from PIL import Image,ImageDraw
root=Path(__file__).resolve().parent/'final';root.mkdir(exist_ok=True);n=270;rate=48000;t=np.arange(n*1600)/rate;y=np.zeros(len(t));rng=np.random.default_rng(39)
# Low, evolving original score with individual impact events aligned to the edit.
for k in range(18):
 a=k*24000;u=np.arange(min(24000,len(t)-a))/rate;freq=[43.65,49,36.71][(k//6)%3]
 bass=.19*np.sin(2*np.pi*(freq*u+1.7*(1-np.exp(-u*16))))*np.exp(-u*6)
 kick=.15*np.sin(2*np.pi*(42*u+2*(1-np.exp(-u*24))))*np.exp(-u*23)
 y[a:a+len(u)]+=bass+kick
for freq,amp in [(87.3,.035),(130.81,.023),(174.61,.018)]:y+=amp*np.sin(2*np.pi*freq*t+.7*np.sin(t*.84))*(.45+.55*np.sin(np.pi*t/9)**2)
for at in [3,6]:
 a=int(at*rate);u=np.arange(min(rate,len(t)-a))/rate;y[a:a+len(u)]+=.028*rng.normal(size=len(u))*np.exp(-7*u)
y*=np.clip(t/.16,0,1)*np.clip((9-t)/.4,0,1)
z=np.stack([y+.016*np.sin(2*np.pi*261.63*t)*np.sin(np.pi*t/9)**2,y*.96-.016*np.sin(2*np.pi*261.63*t)*np.sin(np.pi*t/9)**2],1)
with wave.open(str(root/'score.wav'),'wb') as w:w.setnchannels(2);w.setsampwidth(2);w.setframerate(rate);w.writeframes((np.clip(z*1.4,-.95,.95)*32767).astype('<i2').tobytes())
source=root/'source.mp4';subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=black:s=1280x720:r=30:d=9','-an','-c:v','libx264','-threads','2',str(source)],check=True)
assets={'source':{'path':source,'duration':9.,'has_video':True,'has_audio':False},'score':{'path':root/'score.wav','duration':9.,'has_video':False,'has_audio':True,'music':True}}
for i in range(3):assets[f'shot-{i}']={'path':root/f'shot-{i*90:03d}.mp4','duration':3.,'has_video':True,'has_audio':False}
s=seq.initial(assets);s=seq.apply(s,{'op':'assemble-picture','edits':[{'asset':f'shot-{i}','at':i*90,'length':90,'offset':0} for i in range(3)]},assets)
def put(x):
 global s;s=seq.apply(s,{'op':'put','layer':x},assets)
put({'id':'score','kind':'music','at':0,'length':270,'asset':'score','gain':.93,'duck':False,'fade_in':5,'fade_out':12})
put({'id':'title','kind':'title','at':0,'length':65,'fade_in':10,'fade_out':15,'title':dict(text='S E N T I N E L',x=.5,y=.11,size=.065,color='ivory',style='sans')})
put({'id':'outro','kind':'title','at':222,'length':48,'fade_in':12,'fade_out':7,'title':dict(text='T H E   S I G N A L',x=.5,y=.85,size=.045,color='gold',style='sans')})
# Hard cuts preserve the continuous authored character performance clock.
out=root/'Sentinel-The-Signal.mp4';report=renderer.render(s,assets,out,width=1280,height=720,encoder='cpu');review=deep.review(out,n)
assert report['review']['frames']==270 and report['review']['presentation_clock_verified'] and review['decoded_frames']==270
meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out)]));(root/'film-report.json').write_text(json.dumps({'render':report,'deep_review':review,'streams':meta['streams']},indent=2))
print(json.dumps({'render':report,'deep_review':review},indent=2)[:4000])
thumbs=[]
for t in [.75,2.5,3.7,5.2,6.75,8.3]:
 p=root/f'frame-{t}.png';subprocess.run(['ffmpeg','-v','error','-y','-ss',str(t),'-i',str(out),'-frames:v','1',str(p)],check=True);im=Image.open(p).convert('RGB');im.thumbnail((640,360));thumbs.append(im)
contact=Image.new('RGB',(1280,3*360+64),(12,13,15));d=ImageDraw.Draw(contact);d.text((20,18),'SENTINEL / THE SIGNAL   •   Actual 720p frames',fill=(218,226,226))
for i,im in enumerate(thumbs):contact.paste(im,((i%2)*640,64+(i//2)*360))
contact.save(root/'contact.jpg',quality=92)
