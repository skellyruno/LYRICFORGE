"""Authored line-timed lyrics with explicit crimson emphasis, not transcription."""
import math
from studio_cinematic_music import lrc_lines
from studio_cinematic_captions import timestamp


def styled(text):
    if not isinstance(text,str) or not text.strip() or any(ord(c)<32 for c in text):raise ValueError('Invalid lyric text')
    parts=text.split('*')
    if len(parts)%2==0 or any(not p.strip() for p in parts[1::2]):raise ValueError('Use balanced *crimson emphasis* markers')
    if len(parts)>17 or len(''.join(parts))>112:raise ValueError('Shorten lyric lines to 112 characters and at most eight highlights')
    def escape(s):return s.translate(str.maketrans({'{':'｛','}':'｝','\\':'＼'}))
    return ''.join(escape(p) if i%2==0 else r'{\c&H4E4BE9&}'+escape(p)+r'{\c&HFFFFFF&}' for i,p in enumerate(parts))


def parse(text,frames):
    if type(frames) is not int or not 1<=frames<=54000:raise ValueError('Invalid music video lyric clock')
    rows=lrc_lines(text,frames)
    if not rows:raise ValueError('No lyric lines within the song duration')
    return [dict(start=r['start'],end=min(r['end'],r['start']+120),text=styled(r['text'])) for r in rows]


def build(rows,width,height,*,title=False):
    if type(width) is not int or type(height) is not int or not 16<=width<=3840 or not 16<=height<=3840:raise ValueError('Invalid lyric dimensions')
    size=max(12,round(min(height*.038,width*.034)));margin=round(height*(.19 if title else .075))
    header=f'''[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Lyric,DejaVu Sans,{size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H70000000,0,0,0,0,100,100,0,0,1,{max(1,size*.07):.2f},0,2,{round(width*.08)},{round(width*.08)},{margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    return header+''.join(f"Dialogue: 0,{timestamp(r['start'])},{timestamp(r['end'])},Lyric,,0,0,0,,{r['text']}\n" for r in rows)
