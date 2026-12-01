"""Single-channel projection coverage, matching the legacy 8-bit white-ink proof."""
import cv2 as cv
import numpy as np


def projected_ink(asset, quad, size):
    w,h=size
    if type(w) is not int or type(h) is not int or min(w,h)<8 or max(w,h)>4096:raise ValueError('Invalid projection canvas')
    if asset.ndim!=3 or asset.shape[2]!=4 or asset.dtype!=np.uint8 or min(asset.shape[:2])<2 or max(asset.shape[:2])>4096:raise ValueError('Invalid asset')
    q=np.asarray(quad,np.float32)
    if q.shape!=(4,2) or not np.isfinite(q).all() or not cv.isContourConvex(q) or cv.contourArea(q)<4 or np.max(np.abs(q))>2*max(w,h):raise ValueError('Invalid layer quad')
    ah,aw=asset.shape[:2];m=cv.getPerspectiveTransform(np.float32([[0,0],[aw-1,0],[aw-1,ah-1],[0,ah-1]]),q)
    alpha=asset[:,:,3].astype(np.float32)/255
    warped=cv.warpPerspective(alpha,m,(w,h))
    return np.rint(np.clip(warped,0,1)*255).astype(np.uint8).astype(np.float32)/255
