import numpy as np
import subprocess
import wave
import studio_stem_autosync as s


def wav(path,x):
    with wave.open(str(path),'wb') as w:
        w.setparams((1,2,11025,len(x),'NONE','not compressed'));w.writeframes((np.clip(x,-1,1)*32767).astype('<i2').tobytes())


def test_actual_scratch_match(tmp_path):
    rng=np.random.default_rng(19);sr=11025;t=np.arange(8*sr)/sr;x=np.zeros(len(t))
    for i in range(64):
        a=round(i*.125*sr);n=min(len(x)-a,round(.11*sr));u=np.arange(n)/sr;f=rng.uniform(80,3000)
        x[a:a+n]+=.4*np.sin(2*np.pi*f*u)*np.exp(-18*u)
    mix=tmp_path/'mix.wav';wav(mix,x)
    for key,delay,signal in [('cam-a',1.4,x),('cam-b',2.3,x),('wrong',.8,rng.normal(0,.05,len(x)))]:
        y=np.r_[np.zeros(round(delay*sr)),signal*.6,np.zeros(round((4-delay)*sr))]
        y+=rng.normal(0,.0005,len(y));w=tmp_path/(key+'.wav');wav(w,y)
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=s=160x90:r=30:d=12','-i',str(w),'-c:v','libx264','-threads','1','-c:a','aac','-b:a','96k','-shortest',str(tmp_path/(key+'.mp4'))],check=True)
    assets={'mix':{'path':mix,'duration':8,'has_audio':True},**{key:{'path':tmp_path/(key+'.mp4'),'duration':12,'has_audio':True,'has_video':True} for key in ['cam-a','cam-b','wrong']}}
    state={'layers':[{'id':'score','kind':'music','asset':'mix','at':0,'offset':0,'length':240,'gain':1}]}
    r=s.suggest(state,assets,'score',['cam-a','cam-b','wrong']);print(r)
    assert abs(r['results'][0]['offset']-42)<=1 and abs(r['results'][1]['offset']-69)<=1 and r['results'][2]['offset'] is None
    assets['cam-a']['approved_range']=(45,360)
    assert s.suggest(state,assets,'score',['cam-a'])['results'][0]['offset'] is None


def test_repeat_occurrences_and_drift(tmp_path):
    rng=np.random.default_rng(55);sr=11025
    def signal(seconds):
        x=np.zeros(round(seconds*sr))
        for i in range(round(seconds*8)):
            a=round(i*.125*sr);n=min(len(x)-a,round(.11*sr));u=np.arange(n)/sr
            x[a:a+n]+=.38*np.sin(2*np.pi*rng.uniform(80,3000)*u)*np.exp(-18*u)
        return x
    # Consume the same RNG sequence as the independently discovered failure.
    x=signal(60);delay=7.35
    def camera(key,y):
        y=y*.6+rng.normal(0,.001,len(y));audio=tmp_path/(key+'.wav');video=tmp_path/(key+'.mp4');wav(audio,y);dur=len(y)/sr
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i',f'testsrc2=s=160x90:r=30:d={dur:.6f}','-i',str(audio),'-c:v','libx264','-preset','ultrafast','-threads','1','-c:a','aac','-b:a','96k','-shortest',str(video)],check=True,timeout=60)
        return {'path':video,'duration':dur,'has_audio':True,'has_video':True}
    def match(key,x,cams):
        p=tmp_path/(key+'.wav');wav(p,x);a={key:{'path':p,'duration':len(x)/sr,'has_audio':True},**cams}
        state={'layers':[{'id':'score','kind':'music','asset':key,'at':0,'offset':0,'length':round(len(x)/sr*30),'gain':1}]}
        return s.suggest(state,a,'score',list(cams))['results']
    long=match('long',x,{'long-camera':camera('long-camera',np.r_[np.zeros(round(delay*sr)),x,np.zeros(round((15-delay)*sr))])})
    assert long[0]['offset'] is not None,long
    assert abs(long[0]['offset']-round(delay*30))<=1,long
    y=signal(8);repeat=np.r_[np.zeros(sr),y,np.zeros(sr),y,np.zeros(sr)]
    drift=np.interp(np.arange(round(len(y)*1.02))/1.02,np.arange(len(y)),y)
    hard=match('short',y,{'repeat':camera('repeat',repeat),'drift':camera('drift',np.r_[np.zeros(sr),drift,np.zeros(2*sr)])})
    assert all(row['offset'] is None for row in hard),hard
