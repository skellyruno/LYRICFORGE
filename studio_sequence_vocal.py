"""Review measured local recognition of a saved soundtrack excerpt.
No model downloads, invented word timings, or timeline edits in this module.
"""
import math
from pathlib import Path
import re
import subprocess
import tempfile
import wave
from studio_media_probe import stamp
from studio_voice_alignment import align, normalized


def selection(state,assets,layer):
    rows=[x for x in state['layers'] if x['id']==layer and x['kind'] in ('music','stem') and x['gain']>0]
    if len(rows)!=1:raise ValueError('Choose an audible soundtrack or vocal stem')
    x=rows[0];n=x['length'];off=x['offset'];a=assets[x['asset']]
    if type(n) is not int or not 30<=n<=18000 or type(off) is not int or off<0 or not a.get('has_audio'):raise ValueError('Choose 1–600 seconds of audio')
    lo,hi=a.get('approved_range',(0,math.floor(a['duration']*30+1e-7)))
    if not lo<=off or off+n>hi:raise ValueError('Soundtrack exceeds approved source range')
    return x,Path(a['path']),stamp(a['path'])


def script_lines(text):
    if not isinstance(text,str) or len(text)>20000:raise ValueError('Lyric text exceeds budget')
    lines=[]
    for line in text.splitlines():
        line=line.strip()
        if not line:continue
        if len(line)>500 or any(ord(c)<32 for c in line):raise ValueError('Keep lyric lines under 500 characters')
        words=[{'text':w} for w in line.split() if normalized(w)]
        if not words or any(len(w['text'])>80 for w in words):raise ValueError('Invalid lyric words')
        lines.append({'text':line,'words':words})
    if len(lines)>1000 or sum(len(l['words']) for l in lines)>2000:raise ValueError('Lyric text exceeds word budget')
    return lines


def measured(rows,duration):
    out=[];last=0.
    for row in rows:
        words=[]
        for w in row['words']:
            t=w['text'].strip();a,b=w['start'],w['end'];p=w.get('probability')
            if not t or not normalized(t):continue
            if len(t)>80 or any(ord(c)<32 for c in t) or any(type(x) not in (int,float) or not math.isfinite(x) for x in (a,b)) or not 0<=a<b<=duration+.001 or a<last-.02:raise ValueError('Recognizer returned invalid or overlapping word timestamps')
            a=max(a,last);b=min(b,duration)
            if b<=a:continue
            if p is not None and (type(p) not in (int,float) or not math.isfinite(p) or not 0<=p<=1):raise ValueError('Invalid recognition confidence')
            words.append({'text':t,'start':a,'end':b,**({'probability':p} if p is not None else {})});last=b
        if words:out.append({'text':' '.join(w['text'] for w in words),'words':words,'start':words[0]['start'],'end':words[-1]['end']})
    if not out or len(out)>1000 or sum(len(l['words']) for l in out)>10000:raise ValueError('No usable timed words or recognition budget exceeded')
    return out


def review(state,assets,layer,text,recognize,*,cancel=lambda:None,progress=lambda n:None):
    x,path,version=selection(state,assets,layer);script=script_lines(text);n=x['length'];duration=n/30
    cancel();progress(5)
    with tempfile.TemporaryDirectory(prefix='skell-vocal-') as folder:
        wav=Path(folder)/'excerpt.wav'
        try:
            subprocess.run(['ffmpeg','-v','error','-nostdin','-ss',f"{x['offset']/30:.9f}",'-i',str(path.resolve()),'-map','0:a:0','-vn','-t',f'{duration:.9f}','-ac','1','-ar','16000','-c:a','pcm_s16le',str(wav)],check=True,timeout=90)
        except (OSError,subprocess.SubprocessError) as exc:raise ValueError('Cannot decode selected vocal audio') from exc
        with wave.open(str(wav),'rb') as stream:
            if stream.getnchannels()!=1 or stream.getframerate()!=16000 or abs(stream.getnframes()-round(duration*16000))>32:raise ValueError('Vocal excerpt clock mismatch')
        if stamp(path)!=version:raise ValueError('Vocal source changed during decode')
        cancel();progress(20)
        rows=measured(recognize(wav,duration,cancel),duration)
        cancel()
    if stamp(path)!=version:raise ValueError('Vocal source changed during recognition')
    # Recognition is acoustic evidence, not phoneme-level forced alignment.
    aligned=None
    if script and all(w.get('probability',0)>=.35 for r in rows for w in r['words']):
        aligned=align({'duration':duration,'lines':script},rows,literal_only=True)
    chosen=aligned['lines'] if aligned else rows if not script else []
    words=[{'text':w['text'],'start':round(w['start']+x['at']/30,6),'end':round(w['end']+x['at']/30,6)} for r in chosen for w in r['words']]
    # Whole authored lines use excerpt-relative frames for the music planner.
    lyric_ranges=[];last=0
    if aligned:
        for row in chosen:
            a=max(last,math.ceil(row['start']*30-1e-7));b=min(n,math.ceil(row['end']*30-1e-7))
            if b>a:lyric_ranges.append({'start':a,'end':b,'text':row['text']});last=b
    progress(100)
    return {'layer':layer,'asset':x['asset'],'timeline_start':x['at'],'source_offset':x['offset'],'frames':n,'matched':bool(aligned),'authored':bool(script),'words':words,'lyrics':lyric_ranges,'recognized_text':'\n'.join(r['text'] for r in rows),'recognized_count':sum(len(r['words']) for r in rows),'low_confidence':sum(w.get('probability',0)<.35 for r in rows for w in r['words']),'notice':'Local recognition timestamps; audition before use. Unmatched authored lyrics are not assigned estimated times.'}
