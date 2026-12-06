"""Native ASS captions from authored or previously aligned words, on a 30fps clock.
No transcription or forced alignment is performed here. No raw ASS from users.
"""
import math

STYLES=('subtitles','word-highlight')


def words_on_clock(words,frames):
    if not isinstance(words,list) or not 1<=len(words)<=10000:raise ValueError('Supply 1–10000 timed words')
    if type(frames) is not int or not 1<=frames<=54000:raise ValueError('Invalid caption clock')
    rows=[];last=-1
    for w in words:
        if not isinstance(w,dict):raise ValueError('Invalid timed word')
        a,b,t=w.get('start'),w.get('end'),w.get('text')
        if any(type(x) not in (int,float) or not math.isfinite(x) for x in (a,b)) or not 0<=a<b<=frames/30+.001:raise ValueError('Timed word outside sequence')
        if not isinstance(t,str) or not 0<len(t.strip())<=80 or any(ord(c)<32 for c in t):raise ValueError('Invalid word text')
        if a<last:raise ValueError('Timed words must be ordered')
        last=a
        lo=max(0,math.ceil(a*30-1e-7));hi=min(frames,math.ceil(b*30-1e-7))
        if lo>=hi:continue
        # Caption override tags and line breaks cannot be injected into ASS.
        safe=t.strip().translate(str.maketrans({'{':'｛','}':'｝','\\':'＼'}))
        if rows and rows[-1]['end']>lo:
            rows[-1]['end']=lo
            if rows[-1]['start']>=lo:rows.pop()
        rows.append({'start':lo,'end':hi,'text':safe})
    if not rows:raise ValueError('No timed words visible on the sequence clock')
    return rows


def timestamp(f):
    # ASS is centisecond-based. Round down so frame boundaries are not delayed.
    cs=f*100//30;h,cs=divmod(cs,360000);m,cs=divmod(cs,6000);s,cs=divmod(cs,100)
    return f'{h}:{m:02}:{s:02}.{cs:02}'


def groups(rows):
    result=[];cur=[]
    for w in rows:
        if cur and (len(cur)>=6 or len(' '.join(x['text'] for x in cur))+1+len(w['text'])>36 or w['start']-cur[-1]['end']>12 or w['end']-cur[0]['start']>120):
            result.append(cur);cur=[]
        cur.append(w)
    if cur:result.append(cur)
    return result


def build(words,frames,width,height,style):
    if style not in STYLES:raise ValueError('Unknown caption style')
    if type(width) is not int or type(height) is not int or not 16<=width<=3840 or not 16<=height<=3840:raise ValueError('Invalid caption dimensions')
    rows=words_on_clock(words,frames);size=max(12,round(min(height*.056,width*.041)));margin=round(height*.09)
    head=f'''[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,{size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H70000000,-1,0,0,0,100,100,0,0,1,{max(1,size*.065):.2f},{max(1,size*.035):.2f},2,{round(width*.07)},{round(width*.07)},{margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    events=[]
    def event(a,b,txt):
        if b>a:events.append(f'Dialogue: 0,{timestamp(a)},{timestamp(b)},Default,,0,0,0,,{txt}')
    for group in groups(rows):
        plain=' '.join(w['text'] for w in group)
        if style=='subtitles':event(group[0]['start'],group[-1]['end'],plain);continue
        cursor=group[0]['start']
        for i,w in enumerate(group):
            event(cursor,w['start'],plain)
            parts=[x['text'] if j!=i else r'{\c&H88F49C&}'+x['text']+r'{\c&HFFFFFF&}' for j,x in enumerate(group)]
            event(w['start'],w['end'],' '.join(parts));cursor=w['end']
    return head+'\n'.join(events)+'\n'


def build_vtt(words,frames):
    """Plain caption companion with the same grouped 30fps timings as ASS."""
    from html import escape
    def clock(f):
        ms=f*1000//30;h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
        return f'{h:02}:{m:02}:{s:02}.{ms:03}'
    return 'WEBVTT\n\n'+''.join(f"{clock(g[0]['start'])} --> {clock(g[-1]['end'])}\n"+escape(' '.join(w['text'] for w in g),quote=False)+'\n\n' for g in groups(words_on_clock(words,frames)))
