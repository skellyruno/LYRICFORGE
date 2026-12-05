"""Bounded, exact-frame deduplication and advisory temporal appearance evidence."""
import hashlib
import numpy as np


class SampleEncoder:
    def __init__(self, embed):
        self.embed = embed
        self.cache = {}
        self.requested = 0

    def __call__(self, frame):
        image = np.ascontiguousarray(frame)
        if image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] != 3:
            raise ValueError('Expected RGB appearance sample')
        self.requested += 1
        key = (image.shape, hashlib.sha256(image).digest())
        if key not in self.cache:
            vector = np.asarray(self.embed(image), dtype=np.float32)
            if vector.ndim != 1 or not 2 <= len(vector) <= 4096 or not np.isfinite(vector).all():
                raise ValueError('Invalid appearance embedding')
            norm = np.linalg.norm(vector)
            if not np.isfinite(norm) or norm < 1e-6:
                raise ValueError('Empty appearance embedding')
            self.cache[key] = vector / norm
        return self.cache[key]

    def statistics(self):
        return {'requested': self.requested, 'encoded': len(self.cache),
                'reused': self.requested - len(self.cache)}


def temporal(vectors):
    v = np.stack(vectors)
    scores = np.clip(np.sum(v[:-1] * v[1:], axis=1), -1., 1.)
    return {'adjacent_cosine': [round(float(s), 4) for s in scores],
            'minimum': round(float(scores.min()), 4)}
