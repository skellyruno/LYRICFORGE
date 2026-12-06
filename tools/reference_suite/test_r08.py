import unittest
import cv2 as cv
import numpy as np
import render_native as n
import r07_effects as prior
import r08_effects as fx

class R08Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv.setNumThreads(1)
        cls.frame=np.full((n.H,n.W,3),96,np.uint8)
        cls.logo=np.zeros((220,220),np.uint8);cv.circle(cls.logo,(110,110),90,255,-1)
    def test_edge_preserves_cores(self):
        m=np.zeros((n.H,n.W),np.float32);m[:,500:800]=1;m[:,490:500]=.5
        q=fx.edge_matte(self.frame,m)
        np.testing.assert_array_equal(q[m==0],m[m==0]);np.testing.assert_array_equal(q[m==1],m[m==1]);self.assertLessEqual(float(np.max(np.abs(q-m))),.181)
    def test_invalid_mask(self):
        with self.assertRaises(ValueError):fx.edge_matte(self.frame,np.zeros((10,10)))
    def test_donor_preserves_interior(self):
        m=fx.donor_matte(self.frame,6.,5.8)
        self.assertGreater(m[800,850],.85);self.assertEqual(m[800,100],0)
    def test_apparition_off_exact(self):
        a,b,o,dx=n.GHOSTS[0]
        np.testing.assert_array_equal(fx.apparition(self.frame,self.frame,a-.01,a,b,o,dx),self.frame)
    def test_apparition_spatial_limit(self):
        a,b,o,dx=n.GHOSTS[0];f=fx.apparition(self.frame,self.frame,a+.14,a,b,o,dx)
        self.assertTrue(np.any(f!=self.frame));np.testing.assert_array_equal(f[:,:400],self.frame[:,:400])
    def test_panel_inactive(self):
        f=self.frame.copy();fx.panel(f,self.frame,(100,100,400,200),0);np.testing.assert_array_equal(f,self.frame)
    def test_panel_clips_at_edge(self):
        f=self.frame.copy();fx.panel(f,np.full((100,100,3),180,np.uint8),(-50,100,300,200),1);self.assertEqual(int(f[150,0,0]),180);self.assertEqual(int(f[150,400,0]),96)
    def test_panel_early_visibility(self):
        f=self.frame.copy();fx.panel(f,np.full((100,100,3),200,np.uint8),(100,100,400,200),.25);self.assertGreater(int(f[150,150,0]),96);self.assertLess(int(f[150,150,0]),200);self.assertEqual(int(f[150,490,0]),96)
    def test_collage_end_exact(self):
        for a,b,s in n.COLLAGES:np.testing.assert_array_equal(fx.collage(self.frame,self.frame,s,self.logo,b),self.frame)
    def test_callbacks_not_mutated(self):
        g,c=n.ghost,n.collage;fx.frame_edit(self.frame.copy(),self.frame,8.,self.logo,n.title_asset(),(235,238,232));self.assertIs(n.ghost,g);self.assertIs(n.collage,c)
if __name__=='__main__':unittest.main()
