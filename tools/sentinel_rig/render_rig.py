"""Offline rig showcase. Render actual skinned vertices with offscreen VTK.
No GPU claim: the renderer reports actual driver capabilities.
"""
import argparse, json, subprocess, time
from pathlib import Path
import numpy as np
import vtk
from vtk.util.numpy_support import numpy_to_vtk,numpy_to_vtkIdTypeArray,vtk_to_numpy
import rig

class Render:
    def __init__(self,meshes,width=1280,height=720):
        self.meshes=meshes;self.r=vtk.vtkRenderer();self.w=vtk.vtkEGLRenderWindow();self.w.SetOffScreenRendering(1);self.w.SetSize(width,height);self.w.AddRenderer(self.r);self.w.SetMultiSamples(0);self.r.SetBackground(.008,.012,.022);self.r.AutomaticLightCreationOff();self.r.SetUseFXAA(False)
        self.dynamic=[]
        for m in meshes:
            p=vtk.vtkPolyData();pts=vtk.vtkPoints();pts.SetData(numpy_to_vtk(m['vertices'],deep=True));p.SetPoints(pts)
            f=m['faces'].astype(np.int64);a=vtk.vtkCellArray();a.SetData(numpy_to_vtkIdTypeArray(np.arange(0,3*len(f)+1,3,dtype=np.int64),deep=True),numpy_to_vtkIdTypeArray(f.ravel(),deep=True));p.SetPolys(a)
            n=numpy_to_vtk(m['normals'],deep=True);n.SetName('Normals');p.GetPointData().SetNormals(n)
            # Vertex colors modulate the PBR base color for cloth grain and metal variation.
            color=np.clip((m['colors']*np.array(m['material']['color'])[None,:])**(1/2.2),0,1)
            c=numpy_to_vtk(np.round(color*255).astype(np.uint8),deep=True);c.SetName('Color');p.GetPointData().SetScalars(c)
            mapper=vtk.vtkPolyDataMapper();mapper.SetInputData(p);mapper.SetColorModeToDirectScalars();mapper.ScalarVisibilityOn();act=vtk.vtkActor();act.SetMapper(mapper);pr=act.GetProperty();pr.SetInterpolationToPBR();pr.SetMetallic(m['material']['metallic']);pr.SetRoughness(m['material']['roughness']);self.r.AddActor(act);self.dynamic.append((m,p,pts,n))
        # Cathedral-style architectural stage: beveled columns, lit ribs, tiled floor.
        self.box((0,-.07,-2),(15,.14,18),(.021,.027,.036),.35,.65)
        for i in range(-7,8):
            self.box((i*.80,.004,-2),(.012,.008,16),(.11,.13,.14),.72,.36)
        for z in range(-9,5):self.box((0,.006,z),(15,.008,.012),(.11,.13,.14),.72,.36)
        for z in [-1.7,-4.3,-7.0]:
            for side in [-1,1]:
                x=side*2.35
                self.box((x,1.85,z),(.42,3.7,.42),(.035,.046,.058),.28,.72)
                self.box((x,.18,z),(.64,.36,.64),(.06,.073,.087),.65,.52)
                self.box((x,3.65,z),(.68,.22,.68),(.075,.09,.105),.58,.49)
                self.box((x-side*.221,1.89,z),(.016,2.9,.052),(.35,.55,.57),.3,.38,emissive=(.05,.24,.29))
            # pointed arch ribs across width, actual mesh cylinders
            for side in [-1,1]:
                self.cyl((side*2.35,3.66,z),(side*1.26,4.35,z),.13,(.067,.084,.10));self.cyl((side*1.26,4.35,z),(0,4.85,z),.13,(.067,.084,.10))
        self.box((0,2.15,-9.5),(15,5,.25),(.009,.013,.021),.25,.9)
        for rad in [1.05,1.17]:
            s=vtk.vtkRegularPolygonSource();s.SetNumberOfSides(128);s.SetRadius(rad);s.SetCenter(0,.012,0);s.SetNormal(0,1,0);s.GeneratePolygonOff();mp=vtk.vtkPolyDataMapper();mp.SetInputConnection(s.GetOutputPort());ac=vtk.vtkActor();ac.SetMapper(mp);ac.GetProperty().SetColor(.23,.19,.10);ac.GetProperty().SetLineWidth(2);self.r.AddActor(ac)
        # Fixed set lights, key/rim/fill + hand signal emission.
        self.light((2.1,4.1,3.4),(0,1.7,0),(1,.77,.54),2.05)
        self.light((-3,2.6,-1.8),(0,1.7,0),(.25,.56,1),2.75)
        self.light((-1.8,2.0,3.1),(0,1.7,0),(.37,.47,.66),.35)
        self.light((0,4.5,-5),(0,1.7,0),(.23,.47,.54),1.65)
        self.orb=self.sphere((0,1.2,0),.085,(.12,.78,.48),.22,.32,emissive=(.08,.8,.37))
        self.signal=self.light((0,1.2,0),(0,1.6,0),(.20,1.,.50),.8)
        # Use actual shadow maps when VTK supports them. Not a hardware-GPU claim.
        self.r.SetUseShadows(True)
        self.capture=vtk.vtkWindowToImageFilter();self.capture.SetInput(self.w);self.capture.ReadFrontBufferOff();self.capture.SetInputBufferTypeToRGB()
    def actor(self,src,color,metal,rough,emissive=None):
        mapper=vtk.vtkPolyDataMapper();mapper.SetInputConnection(src.GetOutputPort());a=vtk.vtkActor();a.SetMapper(mapper);p=a.GetProperty();p.SetColor(*color);p.SetInterpolationToPBR();p.SetMetallic(metal);p.SetRoughness(rough)
        if emissive is not None:p.SetEmissiveFactor(*emissive)
        self.r.AddActor(a);return a
    def box(self,center,size,color,metal,rough,emissive=None):
        s=vtk.vtkCubeSource();s.SetCenter(*center);s.SetXLength(size[0]);s.SetYLength(size[1]);s.SetZLength(size[2]);return self.actor(s,color,metal,rough,emissive)
    def cyl(self,a,b,r,color):
        a,b=np.array(a),np.array(b);d=b-a;s=vtk.vtkCylinderSource();s.SetRadius(r);s.SetHeight(np.linalg.norm(d));s.SetResolution(20);act=self.actor(s,color,.55,.45);v=np.array([0,1,0]);u=d/np.linalg.norm(d);axis=np.cross(v,u);ang=np.rad2deg(np.arccos(np.clip(v@u,-1,1)));act.RotateWXYZ(ang,*axis);act.SetPosition(*(a+b)/2);return act
    def sphere(self,center,rad,color,metal,rough,emissive=None):
        s=vtk.vtkSphereSource();s.SetRadius(rad);s.SetThetaResolution(36);s.SetPhiResolution(24);a=self.actor(s,color,metal,rough,emissive);a.SetPosition(*center);return a
    def light(self,pos,target,color,intensity):
        l=vtk.vtkLight();l.SetLightTypeToSceneLight();l.SetPositional(True);l.SetPosition(*pos);l.SetFocalPoint(*target);l.SetColor(*color);l.SetIntensity(intensity);l.SetConeAngle(100);l.SetAttenuationValues(1,.04,.018);self.r.AddLight(l);return l
    def frame(self,t):
        mats,world=rig.transforms(rig.pose(t))
        for m,p,pts,n in self.dynamic:
            v,ns=rig.deform(m,mats);vtk_to_numpy(pts.GetData())[:]=v;vtk_to_numpy(n)[:]=ns;pts.GetData().Modified();pts.Modified();n.Modified();p.Modified()
        hand=world[rig.NAMES['R_wrist']];orb=(hand@np.array([.015,-.17,.10,1]))[:3];self.orb.SetPosition(*orb);self.signal.SetPosition(*orb);self.signal.SetIntensity(.25+.65*np.clip((t-1.2)/3.2,0,1))
        # Three camera compositions over a continuous, shared skeletal clock.
        if t<3:
            p=t/3;ang=-.34+.21*p;d=5.8-.9*p;y=1.52;target=(0,1.35,0)
        elif t<6:
            p=(t-3)/3;ang=-.15+.32*p;d=3.1-.34*p;y=2.12;target=(.07,1.93,.04)
        else:
            p=(t-6)/3;ang=.16+.45*p;d=3.7+1.0*p;y=1.95+.19*p;target=(.05,1.60,0)
        cam=self.r.GetActiveCamera();cam.SetPosition(np.sin(ang)*d,y,np.cos(ang)*d);cam.SetFocalPoint(*target);cam.SetViewUp(0,1,0);cam.SetViewAngle(35);cam.SetClippingRange(.05,40)
        self.w.Render();self.capture.Modified();self.capture.Update();img=self.capture.GetOutput();w,h,_=img.GetDimensions();raw=np.flipud(vtk_to_numpy(img.GetPointData().GetScalars()).reshape(h,w,3)).copy()
        import cv2
        a=raw.astype(np.float32)/255.;light=np.maximum(a-.69,0);a+=cv2.GaussianBlur(light,(0,0),7)*.30
        yy,xx=np.ogrid[-1:1:h*1j,-1:1:w*1j];vig=np.clip(1-.25*(xx*xx+yy*yy),.55,1)
        a*=vig[...,None];return np.round(np.clip(a,0,1)*255).astype(np.uint8)
    def close(self):self.w.Finalize()

def main():
    from PIL import Image
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--preview',action='store_true');p.add_argument('--width',type=int,default=1280);p.add_argument('--height',type=int,default=720);p.add_argument('--start',type=int,default=0);p.add_argument('--frames',type=int,default=270);a=p.parse_args();assert 0<=a.start<a.start+a.frames<=270;a.out.mkdir(parents=True,exist_ok=True);meshes=rig.make_character();rig.export_glb(meshes,a.out/'Sentinel-Rig.glb');r=Render(meshes,a.width,a.height);start=time.monotonic()
    try:
        if a.preview:
            for t in [1.5,4.5,7.5]:Image.fromarray(r.frame(t)).save(a.out/f'preview-{t}.png')
        else:
            target=a.out/f'shot-{a.start:03d}.mp4';cmd=['ffmpeg','-v','error','-y','-f','rawvideo','-pixel_format','rgb24','-video_size',f'{a.width}x{a.height}','-framerate','30','-i','-','-an','-c:v','libx264','-preset','fast','-threads','3','-crf','18','-pix_fmt','yuv420p',str(target)]
            proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
            try:
                for i in range(a.start,a.start+a.frames):
                    proc.stdin.write(r.frame(i/30).tobytes())
                    if i%30==0:print('frame',i,flush=True)
                proc.stdin.close();assert proc.wait()==0
            finally:
                if proc.poll() is None:proc.kill();proc.wait()
        caps=r.w.ReportCapabilities();(a.out/'render-report.json').write_text(json.dumps({'vertices':sum(len(m['vertices']) for m in meshes),'triangles':sum(len(m['faces']) for m in meshes),'bones':len(rig.BONES),'width':a.width,'height':a.height,'elapsed_seconds':time.monotonic()-start,'renderer':caps},indent=2))
    finally:r.close()
if __name__=='__main__':main()
