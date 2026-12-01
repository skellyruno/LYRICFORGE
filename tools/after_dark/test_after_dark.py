"""Small deterministic regressions for the opt-in R03 renderer."""
import io
import unittest
import cv2
import numpy as np
import render_after_dark as r

class AfterDarkTests(unittest.TestCase):
    def test_matte_protects_body_but_not_left_wall(self):
        for t in np.linspace(21.75,23.25,37):
            m=r.foreground(float(t))
            self.assertEqual(m.shape,(r.H,r.W))
            self.assertEqual(m.dtype,np.uint8)
            self.assertEqual(m[400,500],255)
            self.assertEqual(m[400,100],0)
    def test_separate_contours_do_not_convex_hull_fill(self):
        m=r.foreground(22.5)
        self.assertEqual(m[365,330],0)
        self.assertEqual(m[280,330],255)
    def test_alpha_protection_and_holes(self):
        f=np.full((r.H,r.W,3),40,np.uint8);before=f.copy()
        alpha=np.full((64,64),255,np.uint8);alpha[20:44,20:44]=0
        mask=np.zeros((r.H,r.W),np.uint8);mask[:,400:]=255
        r.emblem(f,alpha,(400,250),160,(0,255,0),1,mask)
        np.testing.assert_array_equal(f[:,400:],before[:,400:]);np.testing.assert_array_equal(f[250,380],before[250,380]);self.assertGreater(int(f[180,330,1]),200)
        np.testing.assert_array_equal(f[:,0],before[:,0])
    def test_offscreen_clipping(self):
        f=np.zeros((r.H,r.W,3),np.uint8);a=np.full((32,32),255,np.uint8)
        r.emblem(f,a,(0,0),80,(0,255,0));self.assertEqual(int(f[0,0,1]),255);self.assertEqual(int(f[100,100,1]),0)
        g=f.copy();r.emblem(f,a,(-100,-100),80,(255,255,255));np.testing.assert_array_equal(f,g)
    def test_white_green_ink_independent(self):
        a=np.full((64,64),255,np.uint8);f=np.zeros((r.H,r.W,3),np.uint8);g=f.copy()
        r.emblem(f,a,(480,200),170,(235,238,232));r.emblem(g,a,(480,200),170,(112,191,110));np.testing.assert_array_equal(f[200,480],[235,238,232]);np.testing.assert_array_equal(g[200,480],[112,191,110])
    def test_collage_layouts(self):
        f=np.full((r.H,r.W,3),70,np.uint8);g=np.full_like(f,100);a=np.full((64,64),255,np.uint8)
        for style in ['portrait','contact','triptych']:
            p=r.collage(f,g,style,2.0,a,(112,191,110));self.assertEqual(p.shape,f.shape);self.assertEqual(p.dtype,np.uint8);self.assertFalse(np.array_equal(p,f))
        self.assertFalse(np.array_equal(r.collage(f,g,'portrait',2.0,a,(0,255,0)),r.collage(f,g,'triptych',2.0,a,(0,255,0))))
    def test_timing_and_counts(self):
        self.assertEqual(len(r.GHOSTS),5);self.assertEqual(len(r.COLLAGES),3)
        self.assertEqual(r.fade(10,10,11),0);self.assertEqual(r.fade(10.5,10,11),1);self.assertEqual(r.fade(11,10,11),0)
        self.assertTrue(all(0<=a<b<59.5 for a,b,*_ in r.GHOSTS+r.COLLAGES))
    def test_aspect_preserving_crop(self):
        img=np.zeros((100,200,3),np.uint8);cv2.circle(img,(100,50),20,(255,255,255),-1)
        crop=r.cover(img,100,100);x,y,w,h=cv2.boundingRect(crop[:,:,0]);self.assertLessEqual(abs(w-h),1)
    def test_background_visibility_optimization(self):
        a=np.zeros((220,220),np.uint8);cv2.circle(a,(110,110),90,255,-1)
        center,size,minimum,mean=r.background_placement(a)
        self.assertGreaterEqual(minimum,.65);self.assertGreaterEqual(mean,minimum);self.assertLessEqual(center[0],225);self.assertGreaterEqual(size,390)
    def test_truncated_decoder_fails(self):
        with self.assertRaises(EOFError):r.read(io.BytesIO(b'abc'),r.W*r.H*3)
if __name__=='__main__':unittest.main()
