import pytest
from studio_encoding_budget import hardware_bitrate


@pytest.mark.parametrize('size', [(640, 360), (1280, 720), (1920, 1080), (1080, 1920)])
@pytest.mark.parametrize('speed,factor', [('fast',4.), ('balanced',5.5), ('quality',7.)])
def test_existing_hd_budget_unchanged(size, speed, factor):
    w, h = size
    assert hardware_bitrate(speed,w,h) == round(max(1.5,min(12.,w*h/1_000_000*factor)),1)


def test_uhd_budget_scales_with_quality():
    assert [hardware_bitrate(s,3840,2160) for s in ('fast','balanced','quality')] == [33.2,45.6,48.]
    assert hardware_bitrate('quality',7680,4320) == 48.
    assert hardware_bitrate('quality',2160,3840) == 48.
