import io
import unittest
from unittest.mock import patch
from pathlib import Path
import numpy as np
import render_r06 as r

class ShortWriter(io.BytesIO):
    def write(self, value):
        return super().write(value[:3])

class R06Tests(unittest.TestCase):
    def test_short_write(self):
        out=ShortWriter();r.write_all(out,b'0123456789');self.assertEqual(out.getvalue(),b'0123456789')
    def test_stalled_writer(self):
        class Stall:
            def write(self,b):return 0
        with self.assertRaises(IOError):r.write_all(Stall(),b'a')
    def test_monotonic_luma_curve(self):
        self.assertEqual(int(r.LUT[0]),0);self.assertEqual(int(r.LUT[-1]),255)
        self.assertTrue(np.all(np.diff(r.LUT.astype(int))>=0))
        self.assertGreater(int(r.LUT[16]),16)
    def test_grade_preserves_shape_and_input(self):
        f=np.random.default_rng(4).integers(0,256,(40,64,3),dtype=np.uint8);old=f.copy();g=r.grade(f)
        self.assertEqual(f.shape,g.shape);self.assertEqual(g.dtype,np.uint8);np.testing.assert_array_equal(f,old)
    def test_reject_short_source(self):
        with patch.object(r.sp,'run') as run:
            run.return_value.stdout=b'{"streams":[{"width":1920,"height":1080,"duration":"30"}]}'
            with self.assertRaisesRegex(ValueError,'cover'):r.preflight('short.mov')
    def test_reject_wrong_audio(self):
        with patch.object(r.sp,'run') as run, patch.object(r,'audio_hash',return_value='incorrect'):
            run.return_value.stdout=b'{"streams":[{"width":1920,"height":1080,"duration":"60"}]}'
            with self.assertRaisesRegex(ValueError,'match'):r.preflight('wrong.mov')
    def test_accept_authored_source(self):
        with patch.object(r.sp,'run') as run, patch.object(r,'audio_hash',return_value=r.AUDIO_HASH):
            run.return_value.stdout=b'{"streams":[{"width":1920,"height":1080,"duration":"60"}]}'
            r.preflight('correct.mov')
    def test_never_overwrite(self):
        with patch.object(Path,'exists',return_value=True):
            with self.assertRaises(FileExistsError):r.render('source','logo','existing.mp4')

if __name__=='__main__':unittest.main()
