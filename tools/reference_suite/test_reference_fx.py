import unittest
import cv2 as cv
import numpy as np
import reference_fx as r
import render_native as n

class ReferenceEffects(unittest.TestCase):
 def setUp(self):
  self.f=np.zeros((96,160,3),np.uint8);cv.rectangle(self.f,(40,20),(90,85),(100,140,190),-1);self.d=np.roll(self.f,12,axis=1);self.m=np.zeros((96,160),np.float32);self.m[20:86,40:91]=1
 def test_grades_bypass(self):
  for k in ['sunset','emerald','noir','daylight','monochrome','ritual']:self.assertTrue(np.array_equal(self.f,r.grade(self.f,k,0)))
 def test_monochrome(self):
  o=r.grade(self.f,'monochrome');self.assertTrue(np.array_equal(o[:,:,0],o[:,:,2]))
 def test_spotlight(self):
  o=r.spotlight(np.full_like(self.f,120),(.5,.5),(.2,.2));self.assertGreater(int(o[48,80,0]),int(o[0,0,0]))
 def test_pulse_endpoints(self):
  for p in [0,1]:self.assertTrue(np.array_equal(r.negative(self.f,p),self.f));self.assertTrue(np.array_equal(r.smear(self.f,p),self.f))
 def test_mirror_odd(self):
  a=self.f[:,:159];o=r.mirror(a);self.assertTrue(np.array_equal(o[:,:79],o[:,80:][:,::-1]))
 def test_grain_determinism(self):
  self.assertTrue(np.array_equal(r.film(self.f,3),r.film(self.f,3)));self.assertFalse(np.array_equal(r.film(self.f,3),r.film(self.f,4)))
 def test_portal_protected(self):
  o=r.portal(self.f,self.d,(.2,.2,.6,.6),foreground=np.ones(self.m.shape));self.assertTrue(np.array_equal(o,self.f))
 def test_portal_outside(self):
  o=r.portal(self.f,self.d,(.2,.2,.6,.6));self.assertTrue(np.array_equal(o[:19],self.f[:19]))
 def test_ghost_off(self):
  self.assertTrue(np.array_equal(r.ghost(self.f,self.d,self.m,.5),self.f));self.assertTrue(np.array_equal(r.ghost(self.f,self.d,self.m,.2,foreground=np.ones_like(self.m)),self.f))
 def test_ghost_active(self):
  self.assertFalse(np.array_equal(r.ghost(self.f,self.d,self.m,.2),self.f))
 def test_asset_premultiplied(self):
  a=np.full((16,16,4),255,np.uint8);a[:,:,:3]=(0,255,0);a[:,0,3]=0;o=r.asset(self.f,a,(.5,.7),.3,foreground=np.ones_like(self.m));self.assertTrue(np.array_equal(o,self.f))
 def test_tiny_asset(self):
  a=np.full((16,16,4),255,np.uint8);o=r.asset(self.f,a,(.1,.1),.02);self.assertEqual(o.shape,self.f.shape)
 def test_shadow_surface(self):
  a=np.full((16,16,4),255,np.uint8);a[:,:,3]=0
  surf=np.zeros_like(self.m);self.assertTrue(np.array_equal(r.asset(self.f,a,(.5,.5),.3,shadow=.5,surface=surf),self.f))
 def test_schedule_budget(self):
  cues=[(12,.9),(24,.8),(36,.7),(48,.9)]
  for budget in range(2,9):
   e=r.cue_plan(60,24,cues,budget=budget);self.assertLessEqual(len(e),budget);self.assertEqual(e[0]['at'],0);self.assertEqual(e,r.cue_plan(60,24,cues,budget=budget));self.assertTrue(all(x['at']+x['frames']<=1440 for x in e));self.assertTrue(all(y['at']-x['at']>=168 for x,y in zip(e,e[1:])))
 def test_invalid_masks(self):
  for bad in [np.ones((10,10)),np.full(self.m.shape,np.nan),np.full(self.m.shape,2.)]:
   with self.assertRaises(ValueError):r.ghost(self.f,self.d,bad,.2)
 def test_input_unchanged(self):
  copy=self.f.copy();r.grade(self.f,'ritual');r.ghost(self.f,self.d,self.m,.2);r.portal(self.f,self.d,(.2,.2,.6,.6));self.assertTrue(np.array_equal(copy,self.f))
 def test_native_matte_and_envelope(self):
  a=n.matte_at(22.);b=n.matte_at(22.5);self.assertEqual(a.shape,(1080,1920));self.assertFalse(np.array_equal(a,b));self.assertEqual(n.envelope(1,1,2),0);self.assertEqual(n.envelope(1.5,1,2),1)
 def test_native_crops(self):
  a=np.zeros((96,160,3),np.uint8);cv.circle(a,(80,48),20,(255,255,255),-1);b=n.cover(a,96,96);x,y,w,h=cv.boundingRect(b[:,:,0]);self.assertLessEqual(abs(w-h),1)
if __name__=='__main__':unittest.main()
