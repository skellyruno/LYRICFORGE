"""Deterministic, local music-directed native stage and shared-space visual ranking."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np
import studio_cinema_r19 as cinema
import studio_stage_scene as stage


def visual_rank(audio, text, candidates, *, text_weight=.45):
    """Rank supplied aligned embeddings. No model or semantic inference is bundled."""
    a, t, c = (np.asarray(x, dtype=np.float64) for x in (audio, text, candidates))
    if (a.ndim != 1 or t.shape != a.shape or c.ndim != 2 or c.shape[1:] != a.shape
            or not 1 <= len(a) <= 4096 or not 1 <= len(c) <= 2048
            or not 0 <= text_weight <= 1 or any(not np.isfinite(x).all() for x in (a,t,c))):
        raise ValueError('Invalid aligned embeddings')
    def unit(x):
        scale=np.max(np.abs(x),axis=-1,keepdims=True)
        if np.any(scale==0): raise ValueError('Zero embedding')
        x=x/scale
        return x/np.linalg.norm(x,axis=-1,keepdims=True)
    scores=unit(c) @ ((1-text_weight)*unit(a)+text_weight*unit(t))
    return [(int(i),float(scores[i])) for i in np.argsort(-scores,kind='stable')]


class Score:
    """Time-addressable envelopes and pulses; section timing is advisory, not beat truth."""
    def __init__(self, features, fps=30):
        if type(fps) is not int or fps not in (24,30,60): raise ValueError('Invalid score clock')
        self.duration=features['duration']; self.fps=fps
        if not math.isfinite(self.duration) or not 0<self.duration<=180 or features['fps']!=100:
            raise ValueError('Invalid feature clock')
        self.env={}; self.hits={}
        for k in ('rms','low','mid','high'):
            e=np.asarray(features['envelopes'][k],dtype=float)
            h=np.asarray(features['onsets'][k],dtype=float).reshape(-1,2)
            if (e.shape!=(math.ceil(self.duration*100-1e-8),) or not np.isfinite(e).all() or np.any((e<0)|(e>1))
                    or len(h)>2251 or not np.isfinite(h).all() or np.any(np.diff(h[:,0])<=0)
                    or np.any((h[:,0]<0)|(h[:,0]>=self.duration)) or np.any((h[:,1]<0)|(h[:,1]>1))):
                raise ValueError('Invalid feature data')
            self.env[k]=e; self.hits[k]=h
        self.sections=self._sections()

    def _sections(self):
        total=math.ceil(self.duration*self.fps-1e-9); cuts=[0]
        h=self.hits['rms']
        for nominal in range(3*self.fps,total-2*self.fps,3*self.fps):
            options=[(float(s)-.25*abs(t-nominal/self.fps),int(round(t*self.fps)))
                     for t,s in h if abs(t-nominal/self.fps)<=.4 and int(round(t*self.fps))-cuts[-1]>=2*self.fps and total-int(round(t*self.fps))>=2*self.fps]
            cuts.append(max(options)[1] if options else nominal)
        cuts.append(total)
        motifs=('establish','tension','reveal','aftermath')
        return [dict(start=a,end=b,motif=motifs[min(3,int(i*4/len(cuts[:-1])))]) for i,(a,b) in enumerate(zip(cuts,cuts[1:]))]

    def at(self,t):
        if not math.isfinite(t) or not 0<=t<=self.duration+1/self.fps: raise ValueError('Time outside score')
        out={}
        for k,e in self.env.items():
            x=min(t*100,len(e)-1); i=int(x); f=x-i
            out[k]=float((1-f)*e[i]+f*e[min(i+1,len(e)-1)])
            h=self.hits[k]; j=int(np.searchsorted(h[:,0],t,side='right')); p=h[max(0,j-12):j]
            out[k+'_hit']=float(np.max(p[:,1]*np.exp2(-(t-p[:,0])/.10))) if len(p) else 0.
        return out

    def values(self,scene,t):
        """Modulate trusted R18 uniforms, without changing the source scene or random state."""
        v=stage.time_values(scene,t); s=self.at(t)
        # Continuous camera push, restrained reactive light and object rotation.
        # Blend authored act targets continuously across 450 ms at boundaries.
        profiles={'establish':(1.,1.,1.),'tension':(.87,.78,.65),
                  'reveal':(.73,1.3,1.12),'aftermath':(1.04,.72,.8)}
        idx=next((i for i,q in enumerate(self.sections) if t*self.fps<q['end']),len(self.sections)-1)
        section=self.sections[idx]; target=np.asarray(profiles[section['motif']])
        if idx:
            f=min(1.,max(0.,(t-section['start']/self.fps)/.45)); f=f*f*(3-2*f)
            target=(1-f)*np.asarray(profiles[self.sections[idx-1]['motif']])+f*target
        push=target[0]*(1-.075*s['low_hit']-.035*s['rms'])
        v[:3]=[v[i+3]+(v[i]-v[i+3])*push for i in range(3)]
        v[10]=min(12,v[10]*target[1]*(1+.22*s['mid']+.25*s['low_hit']))
        v[11]=min(2,v[11]*target[2]*(1+.12*s['high']))
        for i in range(int(v[12])):
            v[78+4*i]+=(1 if i%2==0 else -1)*.16*s['mid_hit']
        return v


def render(scene, audio, output, backend, *, fps=30, samples=2, width=640, height=360):
    """Short opt-in native music shot. Original recording remains unchanged."""
    stage.validate(scene); output=Path(output); audio=Path(audio).resolve(strict=True)
    if type(fps) is not int or fps not in (24,30,60): raise ValueError('Invalid output clock')
    duration=scene['frames']/scene['fps']; count=round(duration*fps)
    if abs(count/fps-duration)>1e-7: raise ValueError('Choose an exactly representable output clock')
    if output.exists() or output.is_symlink(): raise FileExistsError(output)
    raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-i',str(audio),'-t',str(duration),'-map','0:a:0','-vn','-ac','1','-ar','16000','-f','f32le','-'],timeout=45)
    x=np.frombuffer(raw,dtype='<f4')
    if abs(len(x)/16000-duration)>.02: raise ValueError('Audio shorter than stage')
    score=Score(cinema.audio_map(x),fps)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.director-',dir=output.parent) as d:
        silent=Path(d)/'silent.mp4'; final=Path(d)/'final.mp4'
        cinema.native_export(scene,silent,backend,width=width,height=height,fps=fps,samples=samples,values_at=lambda t:score.values(scene,t))
        subprocess.run(['ffmpeg','-v','error','-nostdin','-i',str(silent),'-i',str(audio),'-map','0:v:0','-map','1:a:0','-t',str(duration),'-c:v','copy','-c:a','aac','-b:a','256k','-movflags','+faststart',str(final)],check=True,timeout=60)
        meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(final)],timeout=20))['streams']
        v=next(s for s in meta if s['codec_type']=='video'); a=next(s for s in meta if s['codec_type']=='audio')
        if int(v['nb_frames'])!=count or abs(float(a['duration'])-duration)>.05: raise RuntimeError('Mux clock mismatch')
        os.link(final,output)
    return dict(frames=count,fps=fps,sections=score.sections,audio='AAC; original untouched')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('scene',type=Path);p.add_argument('audio',type=Path);p.add_argument('output',type=Path);p.add_argument('--backend',type=Path,required=True);p.add_argument('--fps',type=int,default=30);a=p.parse_args()
    print(json.dumps(render(json.loads(a.scene.read_text()),a.audio,a.output,a.backend,fps=a.fps),indent=2))
