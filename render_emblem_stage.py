"""Operator-only 3D emblem stage proof using optional VTK; no changes to app startup."""
import argparse,json,math,subprocess,time
from pathlib import Path
import numpy as np
import vtk
import cv2
from vtk.util.numpy_support import numpy_to_vtk,numpy_to_vtkIdTypeArray,vtk_to_numpy
from studio_emblem_mesh import mesh,export_glb
from studio_blender_takes import check


def actor(renderer,poly,color,metal=0.,rough=.7):
    mapper=vtk.vtkPolyDataMapper();mapper.SetInputData(poly);a=vtk.vtkActor();a.SetMapper(mapper)
    prop=a.GetProperty();prop.SetInterpolationToPBR();prop.SetColor(*color);prop.SetMetallic(metal);prop.SetRoughness(rough);renderer.AddActor(a);return a


def box(renderer,center,size,color,metal=0.,rough=.7,texture=None):
    cube=vtk.vtkCubeSource();cube.SetCenter(*center);cube.SetXLength(size[0]);cube.SetYLength(size[1]);cube.SetZLength(size[2]);cube.Update();a=actor(renderer,cube.GetOutput(),color,metal,rough)
    if texture is not None:a.GetProperty().SetBaseColorTexture(texture)
    return a


def concrete_texture():
    # Seeded stone mottling plus fine grain, fixed in the object's UV space.
    rng=np.random.default_rng(44);size=512
    noise=np.zeros((size,size),np.float32)
    for scale,weight in ((8,.36),(32,.24),(96,.14),(512,.26)):
        layer=rng.normal(0,1,(scale,scale)).astype(np.float32)
        noise+=weight*cv2.resize(layer,(size,size),interpolation=cv2.INTER_CUBIC)
    gray=np.clip(124+38*noise,55,210).astype(np.uint8)
    rgb=np.stack([gray,gray,np.minimum(gray.astype(int)+5,255).astype(np.uint8)],axis=2)
    im=vtk.vtkImageData();im.SetDimensions(size,size,1);im.GetPointData().SetScalars(numpy_to_vtk(rgb.reshape(-1,3),deep=True))
    tex=vtk.vtkTexture();tex.SetInputData(im);tex.InterpolateOn();tex.MipmapOn();tex.RepeatOn();tex.UseSRGBColorSpaceOn();return tex


class Stage:
    def __init__(self,vertices,faces,width,height,*,duration=3.,motion='orbit',finish='transform',framing='medium'):
        if not .8<=duration<=6 or motion not in ('orbit','locked','push') or finish not in ('steel','crimson','transform') or framing not in ('wide','medium','close','detail'):raise ValueError('Invalid stage direction')
        self.duration,self.motion,self.finish,self.framing=duration,motion,finish,framing
        self.w,self.h=width,height;r=vtk.vtkRenderer();self.r=r;r.SetBackground(.012,.016,.024);r.AutomaticLightCreationOff()
        self.window=vtk.vtkEGLRenderWindow();self.window.SetOffScreenRendering(1);self.window.SetMultiSamples(0);self.window.SetSize(width,height);self.window.AddRenderer(r)
        pts=vtk.vtkPoints();pts.SetData(numpy_to_vtk(vertices,deep=True));cells=vtk.vtkCellArray();cells.SetData(numpy_to_vtkIdTypeArray(np.arange(0,3*len(faces)+1,3,dtype=np.int64),deep=True),numpy_to_vtkIdTypeArray(faces.astype(np.int64).ravel(),deep=True));poly=vtk.vtkPolyData();poly.SetPoints(pts);poly.SetPolys(cells)
        normal=vtk.vtkPolyDataNormals();normal.SetInputData(poly);normal.SplittingOff();normal.ConsistencyOn();normal.AutoOrientNormalsOn();normal.Update()
        self.mark=actor(r,normal.GetOutput(),(.56,.59,.63),.90,.28);self.mark.SetPosition(0,1.64,-.20)
        self.concrete=concrete_texture()
        box(r,(0,-.10,1),(10,.20,10),(.055,.064,.08),.20,.60,self.concrete)
        # Three-dimensional wall panels with small recesses and deliberate material breaks.
        box(r,(0,2.1,-.61),(8,4.2,.25),(.08,.09,.10),.10,.82,self.concrete)
        for x in (-3.0,-1.65,1.65,3.0):
            box(r,(x,1.95,-.31),(.27,3.9,.46),(.055,.065,.08),.45,.48,self.concrete)
            box(r,(x,1.95,-.065),(.025,3.56,.025),(.25,.28,.32),.68,.34)
            box(r,(x,.16,-.24),(.43,.32,.55),(.09,.10,.12),.50,.45)
        box(r,(0,3.24,-.36),(6.2,.18,.34),(.105,.12,.14),.5,.43)
        box(r,(0,.40,-.34),(6.2,.14,.30),(.10,.11,.13),.45,.43)
        # Backplate and four mount points physically behind the extruded mark.
        box(r,(0,1.64,-.38),(1.98,1.98,.12),(.025,.03,.036),.20,.72,self.concrete)
        for x in (-.90,.90):
            for y in (.74,2.54):box(r,(x,y,-.30),(.07,.07,.06),(.25,.27,.29),.80,.28)
        self.lights=[]
        for pos,col,intensity in [((-2.8,3.7,3.8),(1.,.83,.65),.95),((2.6,2.2,2.5),(.25,.52,1.),.70),((0,.8,3.),(.52,.58,.69),.18),((1.7,3.2,1.),(1.,.10,.07),.35)]:
            light=vtk.vtkLight();light.SetLightTypeToSceneLight();light.SetPosition(*pos);light.SetFocalPoint(0,1.64,-.2);light.SetColor(*col);light.SetIntensity(intensity);r.AddLight(light);self.lights.append(light)
        # Small deterministic environment texture for image-based metallic lighting.
        yy,xx=np.mgrid[0:64,0:128];u=xx/128;v=yy/64
        env=np.full((64,128,3),.025,np.float32)
        for center,spread,color in [((.18,.30),(.10,.15),(.95,.82,.65)),((.70,.38),(.15,.12),(.25,.50,1.0)),((.40,.14),(.18,.07),(.62,.70,.8))]:
            a=np.exp(-((u-center[0])/spread[0])**2-((v-center[1])/spread[1])**2);env+=a[:,:,None]*np.asarray(color)
        im=vtk.vtkImageData();im.SetDimensions(128,64,1);im.GetPointData().SetScalars(numpy_to_vtk(env.reshape(-1,3),deep=True));tex=vtk.vtkTexture();tex.SetInputData(im);tex.InterpolateOn();tex.MipmapOn();tex.SetColorModeToDirectScalars();r.SetEnvironmentTexture(tex);r.UseImageBasedLightingOn();self.tex=tex
        cam=r.GetActiveCamera();cam.SetViewAngle(35);cam.SetViewUp(0,1,0);cam.SetClippingRange(.05,30)
        self.capture=vtk.vtkWindowToImageFilter();self.capture.SetInput(self.window);self.capture.SetInputBufferTypeToRGB();self.capture.ReadFrontBufferOff()

    def frame(self,t):
        q=min(1.,max(0.,t/self.duration));q=q*q*(3-2*q)
        base={'wide':5.8,'medium':4.6,'close':3.6,'detail':2.9}[self.framing]
        angle=math.radians(-29+54*q if self.motion=='orbit' else -8)
        radius=base-(.65*q if self.motion!='locked' else 0.)
        cam=self.r.GetActiveCamera();cam.SetPosition(radius*math.sin(angle),1.65+(.20*math.sin(math.pi*q) if self.motion!='locked' else 0.),radius*math.cos(angle));cam.SetFocalPoint(0,1.55,-.3)
        change=0. if self.finish=='steel' else 1. if self.finish=='crimson' else max(0.,min(1.,(q-.45)/.48));self.mark.GetProperty().SetColor(.56-.08*change,.59-.52*change,.63-.55*change);self.lights[-1].SetIntensity(.30+.70*change)
        self.window.Render();self.capture.Modified();self.capture.Update();image=self.capture.GetOutput();a=vtk_to_numpy(image.GetPointData().GetScalars()).reshape(self.h,self.w,3)[::-1].copy()
        if a.std()<3:raise RuntimeError('Blank 3D render')
        return a

    def close(self):self.window.Finalize()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('artwork',type=Path);p.add_argument('out',type=Path);p.add_argument('--width',type=int,default=1280);p.add_argument('--height',type=int,default=720);p.add_argument('--frames',type=int,default=90);p.add_argument('--motion',choices=('orbit','locked','push'),default='orbit');p.add_argument('--finish',choices=('steel','crimson','transform'),default='transform');p.add_argument('--framing',choices=('wide','medium','close','detail'),default='medium');a=p.parse_args()
    if (a.width,a.height) not in ((640,360),(1280,720),(1920,1080)) or not 24<=a.frames<=180:raise ValueError('Unsupported proof clock')
    a.out.mkdir(parents=True,exist_ok=False);report=export_glb(a.artwork,a.out/'Emblem.glb');v,f=mesh(a.artwork);r=Stage(v,f,a.width,a.height,duration=a.frames/30,motion=a.motion,finish=a.finish,framing=a.framing);video=a.out/'Emblem-Stage.mp4';started=time.monotonic()
    proc=subprocess.Popen(['ffmpeg','-v','error','-nostdin','-f','rawvideo','-pix_fmt','rgb24','-s',f'{a.width}x{a.height}','-r','30','-i','-','-an','-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-crf','17','-video_track_timescale','30000','-movflags','+faststart',str(video)],stdin=subprocess.PIPE)
    try:
        for i in range(a.frames):proc.stdin.write(r.frame(i/30).tobytes())
        proc.stdin.close()
        if proc.wait(timeout=90):raise RuntimeError('Emblem encoding failed')
        check(video,a.frames,a.width,a.height)
        subprocess.run(['ffmpeg','-v','error','-i',str(video),'-f','null','-'],check=True,timeout=90)
    finally:
        if proc.poll() is None:proc.kill();proc.wait()
        r.close()
    report.update(frames=a.frames,width=a.width,height=a.height,motion=a.motion,finish=a.finish,framing=a.framing,seconds=round(time.monotonic()-started,3),renderer='VTK EGL',note='Authored 3D set; no live-action reconstruction, physical GPU benchmark or shadow-ray validation')
    (a.out/'report.json').write_text(json.dumps(report,indent=2))


if __name__=='__main__':main()
