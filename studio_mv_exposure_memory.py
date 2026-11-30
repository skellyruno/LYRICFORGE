"""Opt-in low-light crop recognition; separately calibrated fixed exposure view.
No inferred human identities. Original pixels remain the only matte input.
"""
import cv2 as cv
import numpy as np
from studio_mv_part_crop_memory import PartCropMemory

_LUT=np.rint(255*(np.arange(256)/255.)**.65).astype(np.uint8)

class ExposurePartCropMemory(PartCropMemory):
    """Require the existing raw calibration, then calibrate a fixed brightened
    view on the same explicit positive/negative split. Never lower raw threshold
    or weaken the minimum part margins. Only retry genuinely dark crops.
    """
    def _dark(self,crop):
        return float(np.median(cv.cvtColor(crop,cv.COLOR_BGR2GRAY)))<=40.

    def _exposed(self,crop):
        return cv.LUT(crop,_LUT)

    def calibrate(self,name,positive,negative):
        raw=super().calibrate(name,positive,negative)
        self.policy.clear()
        def scores(crop,positive):
            views=[self.evidence(crop)]
            if self._dark(crop):views.append(self.evidence(self._exposed(crop)))
            if positive and any(r['crop_score']>.99999 for r in views):raise ValueError('Calibration positives duplicate enrollment')
            if positive:views=[r for r in views if min(r['parts'])>=.025]
            if not views:raise ValueError('Missing complete object part evidence')
            return max(r['score'] for r in views)
        lo=min(scores(c,True) for c in positive);hi=max(scores(c,False) for c in negative)
        if lo-hi<.06:raise ValueError('Exposure crop calibration not separable')
        threshold=max(raw['threshold'],(lo+hi)/2)
        if lo<threshold or hi>=threshold:raise ValueError('Exposure crop threshold not separable')
        self.policy[name]=dict(threshold=threshold,positive_floor=lo,negative_ceiling=hi,raw_threshold=raw['threshold'],exposure=True)
        return dict(self.policy[name])

    def query(self,crop):
        p=self.policy.get(self.name)
        if not p or p.get('exposure') is not True:return None
        r=self.evidence(crop)
        if r['score']>=p['threshold'] and min(r['parts'])>=.025:
            return dict(r,object=self.name,threshold=p['threshold'],exposure_view='raw')
        if not self._dark(crop):return None
        r=self.evidence(self._exposed(crop))
        if r['score']<p['threshold'] or min(r['parts'])<.025:return None
        return dict(r,object=self.name,threshold=p['threshold'],exposure_view='gamma')
