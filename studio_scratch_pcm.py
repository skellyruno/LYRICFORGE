"""Bounded scratch-audio coverage without inventing missing camera samples."""
import numpy as np


def checked_pcm(raw, expected, rate, *, terminal_camera=False):
    if len(raw)%4 or type(expected) is not int or expected<=0 or rate<=0:
        raise ValueError('Invalid scratch PCM clock')
    pcm=np.frombuffer(raw,dtype='<f4')
    # Some AAC decoders drop or expose a final codec frame at EOF. The
    # terminal camera path may inspect those real samples, but may not pad
    # missing audio or claim that the omitted tail was covered.
    tolerance=round(rate*(.125 if terminal_camera else .02))
    if not len(pcm) or abs(len(pcm)-expected)>tolerance or not np.isfinite(pcm).all():
        raise ValueError(f'Scratch audio has incomplete coverage: decoded {len(pcm)} of {expected} samples')
    result=pcm[:expected]
    if terminal_camera:
        return result
    return np.pad(result,(0,max(0,expected-len(result))))


def covered_frames(samples, rate):
    # Floor rather than round: never extend a camera into an unobserved tail.
    return len(samples)*30//rate
