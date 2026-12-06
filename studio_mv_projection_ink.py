"""Single-channel projection coverage, matching the legacy 8-bit white-ink proof."""
from functools import lru_cache
import cv2 as cv
import numpy as np


def _quantize(warped):
    return np.rint(np.clip(warped,0,1)*255).astype(np.uint8).astype(np.float32)/255


def _legacy_warp(alpha,m,size):
    # Use the identical four-channel interpolation kernel as the original
    # compositor. Other channels are unused; no full RGB composition needed.
    rgba=np.repeat(alpha[:,:,None],4,axis=2)
    return cv.warpPerspective(rgba,m,size)[:,:,0]


@lru_cache(maxsize=1)
def _single_channel_compatible():
    # New OpenCV releases can choose different interpolation kernels.
    # Only use the cheaper path on the pinned, tested release.
    if cv.__version__!='4.13.0':return False
    alpha=np.random.default_rng(41).integers(0,256,(71,91,4),dtype=np.uint8)[:,:,3].astype(np.float32)/255
    corners=np.float32([[0,0],[90,0],[90,70],[0,70]])
    for quad in ([[20,10],[260,30],[245,160],[5,150]],[[-50,5],[300,0],[300,170],[-40,180]],[[150,50],[180,60],[177,95],[141,89]]):
        m=cv.getPerspectiveTransform(corners,np.float32(quad))
        if not np.array_equal(_quantize(cv.warpPerspective(alpha,m,(320,180))),_quantize(_legacy_warp(alpha,m,(320,180)))):return False
    return True


def projected_ink(asset, quad, size):
    w,h=size
    if type(w) is not int or type(h) is not int or min(w,h)<8 or max(w,h)>4096:raise ValueError('Invalid projection canvas')
    if asset.ndim!=3 or asset.shape[2]!=4 or asset.dtype!=np.uint8 or min(asset.shape[:2])<2 or max(asset.shape[:2])>4096:raise ValueError('Invalid asset')
    q=np.asarray(quad,np.float32)
    if q.shape!=(4,2) or not np.isfinite(q).all() or not cv.isContourConvex(q) or cv.contourArea(q)<4 or np.max(np.abs(q))>2*max(w,h):raise ValueError('Invalid layer quad')
    ah,aw=asset.shape[:2];m=cv.getPerspectiveTransform(np.float32([[0,0],[aw-1,0],[aw-1,ah-1],[0,ah-1]]),q)
    alpha=asset[:,:,3].astype(np.float32)/255
    warped=cv.warpPerspective(alpha,m,(w,h)) if _single_channel_compatible() else _legacy_warp(alpha,m,(w,h))
    return _quantize(warped)
