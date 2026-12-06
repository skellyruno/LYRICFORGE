"""Exact audio packet coverage on the rendered 48 kHz sample clock."""
from fractions import Fraction


def canonical_audio_packets(packets,time_base,frames):
    try:
        if type(frames) is not int or not 1<=frames<=54000 or not 1<=len(packets)<=100000:return False
        tick=Fraction(time_base)*48000
        if tick<=0:return False
        total=frames*1600;cursor=0;previous=None
        for p in packets:
            start=Fraction(int(p['pts']))*tick
            duration=Fraction(int(p['duration']))*tick
            if start.denominator!=1 or duration.denominator!=1 or duration<=0:return False
            start=int(start);end=start+int(duration)
            # AAC priming may begin before zero. The real presentation span
            # must be contiguous, without skipped or overlapping samples.
            if previous is not None and start!=previous:return False
            if start< -4096 or end>total:return False
            previous=end
            if end<=0:continue
            if max(0,start)!=cursor:return False
            cursor=end
        return cursor==total
    except (ValueError,TypeError,KeyError,ZeroDivisionError,OverflowError):return False
