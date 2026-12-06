import os
import numpy as np
from PIL import Image,ImageDraw
import pytest
import studio_emblem_mesh as e

pytestmark=pytest.mark.skipif(os.environ.get('SKELL_REQUIRE_EMBLEM')!='1',reason='Optional VTK/mesh runtime exercised in dedicated cinematic CI')


def artwork(tmp_path):
    im=Image.new('RGBA',(180,160));d=ImageDraw.Draw(im);d.ellipse((12,5,168,154),fill='white');d.ellipse((42,38,79,85),fill=(0,0,0,0));d.ellipse((101,38,138,85),fill=(0,0,0,0));p=tmp_path/'art.png';im.save(p);return p


def test_extruded_mesh_is_closed_with_holes(tmp_path):
    import trimesh
    p=artwork(tmp_path);v,f=e.mesh(p);m=trimesh.Trimesh(vertices=v,faces=f,process=False)
    assert m.is_watertight and m.is_winding_consistent and m.volume>0 and m.euler_number==-2
    assert .14<np.ptp(v[:,2])<.18
    target=tmp_path/'emblem.glb';report=e.export_glb(p,target);assert report['triangles']==len(f)
    loaded=trimesh.load(target,force='scene');assert len(loaded.geometry)==1
    with pytest.raises(FileExistsError):e.export_glb(p,target)
    with pytest.raises(ValueError):e.mesh(p,resolution=4096)


def test_actual_3d_pixels(tmp_path):
    from render_emblem_stage import Stage
    v,f=e.mesh(artwork(tmp_path));stage=Stage(v,f,640,360)
    try:
        a,b=stage.frame(0),stage.frame(2.9)
        assert a.shape==b.shape==(360,640,3) and a.std()>4 and b.std()>4
        assert np.mean(np.abs(a.astype(float)-b))>4
        Image.fromarray(b).save(tmp_path/'real-3d-stage.png')
    finally:stage.close()
