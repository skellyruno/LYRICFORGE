"""Optional offline mesh authoring: extrude the alpha silhouette of authorized artwork.
No scene reconstruction or client-supplied executable code; mesh units are metres.
"""
from pathlib import Path
import numpy as np
from PIL import Image


def mesh(source,*,resolution=224,depth=.16,bevel=.035):
    from scipy.ndimage import distance_transform_edt
    from skimage.measure import marching_cubes
    if type(resolution) is not int or not 64<=resolution<=256 or not .06<=depth<=.35 or not .008<=bevel<=min(.08,depth*.45):raise ValueError('Invalid emblem mesh parameters')
    source=Path(source)
    if not source.is_file() or source.stat().st_size>8*1024*1024:raise ValueError('Choose a bounded transparent PNG')
    with Image.open(source) as im:
        if im.format!='PNG' or not 16<=im.width<=4096 or not 16<=im.height<=4096 or im.width*im.height>8_000_000:raise ValueError('Invalid emblem PNG')
        alpha=im.convert('RGBA').getchannel('A');box=alpha.getbbox()
        if box is None:raise ValueError('Empty emblem')
        alpha=alpha.crop(box);alpha.thumbnail((resolution,resolution),Image.Resampling.LANCZOS)
        mask=np.asarray(alpha)>=128
    if min(mask.shape)<8 or not mask.any() or mask.mean()>.98:raise ValueError('Emblem must have a usable transparent silhouette')
    step=1.6/max(mask.shape);pad=5;mask=np.pad(mask[::-1],pad).T
    d=(distance_transform_edt(~mask)-distance_transform_edt(mask))*step
    # Half-voxel offset places the zero crossing between the sampled pixels.
    d-=np.sign(d)*step*.5
    nz=max(12,round((depth+8*step)/step));z=(np.arange(nz+1)-nz/2)*step
    a=d[:,:,None]+bevel;b=np.abs(z)[None,None,:]-depth/2+bevel
    field=np.sqrt(np.maximum(a,0)**2+np.maximum(b,0)**2)+np.minimum(np.maximum(a,b),0)-bevel
    v,f,_,_=marching_cubes(field.astype(np.float32),0,spacing=(step,step,step),allow_degenerate=False)
    v-=np.array([(mask.shape[0]-1)*step/2,(mask.shape[1]-1)*step/2,nz*step/2]);f=f.astype(np.int32)
    tri=v[f];volume=float(np.einsum('ij,ij->i',tri[:,0],np.cross(tri[:,1],tri[:,2])).sum()/6)
    if volume<0:f=f[:,::-1].copy();volume=-volume
    if not np.isfinite(v).all() or volume<=0 or len(f)>500_000:raise ValueError('Invalid emblem geometry')
    return v.astype(np.float32),f


def export_glb(source,target,**options):
    import trimesh
    v,f=mesh(source,**options);m=trimesh.Trimesh(vertices=v,faces=f,process=False)
    if not m.is_watertight or not m.is_winding_consistent:raise ValueError('Emblem silhouette did not form a closed mesh')
    m.visual=trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(name='Brushed emblem steel',baseColorFactor=[.55,.57,.61,1],metallicFactor=.92,roughnessFactor=.31))
    target=Path(target)
    with target.open('xb') as out:out.write(trimesh.Scene(m).export(file_type='glb'))
    return {'vertices':len(v),'triangles':len(f),'watertight':True,'depth_m':float(np.ptp(v[:,2])),'volume_m3':float(m.volume)}
