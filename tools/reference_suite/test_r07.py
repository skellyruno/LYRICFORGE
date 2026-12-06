import io,unittest
from unittest.mock import patch
import cv2 as cv
import numpy as np
import render_native as n
import r07_effects as fx
import render_r07 as r

class R07Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv.setNumThreads(1)
        cls.frame=np.full((n.H,n.W,3),90,np.uint8)
        cls.donor=cls.frame.copy();cv.rectangle(cls.donor,(650,150),(1000,1079),(25,32,39),-1)
        cls.logo=np.zeros((220,220),np.uint8);cv.circle(cls.logo,(110,110),90,255,-1)
    def test_blink_bounds(self):
        for a,b,_,_ in n.GHOSTS:
            samples=np.array([fx.blink(t,a,b) for t in np.linspace(a-.2,b+.2,200)])
            self.assertTrue(np.all((samples>=0)&(samples<=1)))
            self.assertEqual(fx.blink(a-.1,a,b),0);self.assertEqual(fx.blink(b+.1,a,b),0)
            self.assertGreater(samples.max(),.8);self.assertLess(fx.blink(a+.25,a,b),.15)
    def test_mask_finite_and_bounded(self):
        for a,b,_,_ in n.GHOSTS:
            m=fx.donor_matte(self.donor,(a+b)/2,a)
            self.assertEqual(m.shape,(n.H,n.W));self.assertTrue(np.isfinite(m).all());self.assertTrue(np.all((m>=0)&(m<=1)))
            self.assertGreater(m.max(),.5);self.assertLess(m.mean(),.55)
    def test_wall_suppressed(self):
        bright=np.full_like(self.frame,130);bright[600:,680:900]=30
        m=fx.donor_matte(bright,6.,5.8)
        self.assertLess(m[850,1000],m[850,800])
    def test_off_event_exact(self):
        a,b,o,dx=n.GHOSTS[0];np.testing.assert_array_equal(fx.apparition(self.frame,self.donor,a-.2,a,b,o,dx),self.frame)
    def test_apparition_bounded_region(self):
        a,b,o,dx=n.GHOSTS[0];f=fx.apparition(self.frame,self.donor,a+.14,a,b,o,dx)
        self.assertEqual(f.dtype,np.uint8);self.assertEqual(f.shape,self.frame.shape)
        self.assertTrue(np.any(f!=self.frame));np.testing.assert_array_equal(f[:,:400],self.frame[:,:400])
        np.testing.assert_array_equal(self.frame,np.full_like(self.frame,90))
    def test_collage_output(self):
        for style in ('portrait','contact','triptych'):
            f=fx.collage(self.frame,self.donor,style,self.logo)
            self.assertEqual(f.shape,self.frame.shape);self.assertEqual(f.dtype,np.uint8)
            self.assertTrue(np.any(f!=self.frame))
    def test_grade_monotonic(self):
        self.assertTrue(np.all(np.diff(r.LUT.astype(int))>=0));self.assertEqual(int(r.LUT[0]),0);self.assertEqual(int(r.LUT[-1]),255)
    def test_write_all(self):
        class Short(io.BytesIO):
            def write(self,v):return super().write(v[:3])
        f=Short();r.write_all(f,b'0123456789');self.assertEqual(f.getvalue(),b'0123456789')
    def test_wrong_audio(self):
        with patch.object(r.sp,'run') as run,patch.object(r,'audio_hash',return_value='wrong'):
            run.return_value.stdout=b'{"streams":[{"width":1920,"height":1080,"duration":"60"}]}'
            with self.assertRaisesRegex(ValueError,'match'):r.preflight('bad.mov')
if __name__=='__main__':unittest.main()
