"""Optional offline static-avatar render path; no editor or installer dependency.
User-owned local GLB only, explicitly SHA-pinned. No animation or identity claims.
"""
import hashlib
import json
import math
from pathlib import Path
import struct
import cv2 as cv
import numpy as np


def verify_glb(path, sha256):
    path=Path(path)
    if not path.is_file() or path.is_symlink() or not 20<=path.stat().st_size<=128*1024*1024:
        raise ValueError('Invalid local avatar file')
    with path.open('rb') as f:
        digest=hashlib.file_digest(f,'sha256').hexdigest()
        if digest!=sha256:raise ValueError('Avatar checksum mismatch')
        f.seek(0);magic,version,length=struct.unpack('<4sII',f.read(12));size,kind=struct.unpack('<I4s',f.read(8))
        if magic!=b'glTF' or version!=2 or length!=path.stat().st_size or kind!=b'JSON' or not 2<=size<=min(length-20,4*1024*1024):
            raise ValueError('Invalid GLB header')
        try:doc=json.loads(f.read(size))
        except (UnicodeError,ValueError) as exc:raise ValueError('Invalid GLB JSON') from exc
    if not isinstance(doc,dict) or doc.get('asset',{}).get('version')!='2.0' or not doc.get('meshes'):
        raise ValueError('Missing GLB mesh data')
    if any('uri' in x for k in ('buffers','images') for x in doc.get(k,[])):
        raise ValueError('Avatar must be self-contained')
    if doc.get('skins') or doc.get('animations'):
        raise ValueError('Static avatar renderer does not support rigs or animations')
    return {'sha256':digest,'meshes':len(doc['meshes']),'images':len(doc.get('images',[]))}


class StaticAvatar:
    def __init__(self,path,sha256,size=(640,720)):
        self.info=verify_glb(path,sha256)
        w,h=size
        if any(type(v) is not int or not 128<=v<=1920 for v in size):raise ValueError('Invalid avatar render size')
        import vtk
        from vtk.util.numpy_support import vtk_to_numpy
        self.vtk=vtk;self.convert=vtk_to_numpy;self.size=(w,h)
        self.window=vtk.vtkRenderWindow();self.window.SetOffScreenRendering(1);self.window.SetSize(w,h);self.window.SetAlphaBitPlanes(1);self.window.SetMultiSamples(0)
        self.importer=vtk.vtkGLTFImporter();self.importer.SetFileName(str(path));self.importer.SetRenderWindow(self.window);self.importer.Update()
        self.renderer=self.importer.GetRenderer();r=self.renderer;r.SetBackground(0,0,0);r.SetBackgroundAlpha(0)
        bounds=np.asarray(r.ComputeVisiblePropBounds(),dtype=np.float64).reshape(3,2)
        if not np.isfinite(bounds).all() or np.any(bounds[:,1]<=bounds[:,0]):self.close();raise ValueError('Invalid avatar scene bounds')
        self.center=bounds.mean(axis=1);extent=(bounds[:,1]-bounds[:,0])/2
        self.distance=max(1.,float(np.linalg.norm(extent))*5)
        self.camera=r.GetActiveCamera();self.camera.ParallelProjectionOn();self.camera.SetParallelScale(1.12*max(extent[1],math.hypot(extent[0],extent[2])*h/w));self.camera.SetViewUp(0,1,0);self.camera.SetFocalPoint(*self.center)
        r.RemoveAllLights()
        for pos,intensity,color in [((-3,4,6),1.,(1.,.95,.9)),((4,0,5),.5,(.8,.9,1.)),((2,1,-6),.9,(.2,.9,.4)),((-2,1,-6),.7,(.2,.8,.4))]:
            light=vtk.vtkLight();light.SetLightTypeToSceneLight();light.SetPosition(*(self.center+np.asarray(pos)*self.distance/5));light.SetFocalPoint(*self.center);light.SetIntensity(intensity);light.SetColor(*color);r.AddLight(light)

    def view(self,degrees):
        if not math.isfinite(degrees) or not -180<=degrees<=180:raise ValueError('Invalid avatar angle')
        a=math.radians(degrees);pos=self.center+self.distance*np.array([math.sin(a),0,math.cos(a)])
        self.camera.SetPosition(*pos);self.renderer.ResetCameraClippingRange();self.window.Render()
        cap=self.vtk.vtkWindowToImageFilter();cap.SetInput(self.window);cap.SetInputBufferTypeToRGBA();cap.ReadFrontBufferOff();cap.Update()
        w,h=self.size;pixels=self.convert(cap.GetOutput().GetPointData().GetScalars()).reshape(h,w,4)[::-1].copy()
        alpha=pixels[:,:,3];support=alpha>127
        if not .005<=support.mean()<=.85 or support[:2].any() or support[-2:].any() or support[:,:2].any() or support[:,-2:].any():
            raise ValueError('Avatar render empty or clipped')
        return cv.cvtColor(pixels,cv.COLOR_RGBA2BGRA)

    def close(self):
        self.window.Finalize()


def composite_avatar(background,avatar,center,height,opacity=1.,bottom_fade=0.):
    """Premultiplied resampling. Explicit artistic screen-space placement only."""
    if background.dtype!=np.uint8 or background.ndim!=3 or background.shape[2]!=3 or avatar.dtype!=np.uint8 or avatar.ndim!=3 or avatar.shape[2]!=4:
        raise ValueError('Expected BGR background and BGRA avatar')
    if len(center)!=2 or not all(math.isfinite(v) and 0<=v<=1 for v in center) or not .05<=height<=1 or not 0<=opacity<=1 or not 0<=bottom_fade<=.3:
        raise ValueError('Invalid avatar placement')
    h,w=background.shape[:2];ah,aw=avatar.shape[:2];target_h=max(1,round(h*height));target_w=max(1,round(target_h*aw/ah))
    if target_w>w or target_h>h:raise ValueError('Avatar placement exceeds canvas')
    x=round(w*center[0]-target_w/2);y=round(h*center[1]-target_h/2)
    if x<0 or y<0 or x+target_w>w or y+target_h>h:raise ValueError('Avatar placement would clip')
    rgba=avatar.astype(np.float32)/255.;a=rgba[:,:,3:4];rgba[:,:,:3]*=a
    if bottom_fade:
        rows=np.where(a[:,:,0]>.01)[0]
        if not len(rows):raise ValueError('Empty avatar alpha')
        low,high=rows.min(),rows.max();f=np.clip((high-np.arange(ah))/(max(1.,(high-low)*bottom_fade)),0,1);rgba*=f[:,None,None]
    rgba=cv.resize(rgba,(target_w,target_h),interpolation=cv.INTER_AREA if target_h<ah else cv.INTER_LINEAR)*opacity
    out=background.copy();region=out[y:y+target_h,x:x+target_w];region[:]=np.rint(np.clip(rgba[:,:,:3]+region.astype(np.float32)/255.*(1-rgba[:,:,3:4]),0,1)*255).astype(np.uint8)
    return out
