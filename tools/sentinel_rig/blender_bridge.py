"""Operator-only conversion to existing Skell Motion trusted Blender take templates.

blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python blender_bridge.py -- Sentinel-Rig.glb output-dir
Not invoked by a remote project or arbitrary uploaded script.
"""
import sys
from pathlib import Path
import json
import bpy
from mathutils import Vector

src,dest=map(Path,sys.argv[sys.argv.index('--')+1:])
src=src.resolve(strict=True);dest=dest.resolve();dest.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.render.fps=30
scene.render.fps_base=1
bpy.ops.import_scene.gltf(filepath=str(src))
armatures=[o for o in scene.objects if o.type=='ARMATURE']
assert len(armatures)==1,'Expected one imported character armature'
arm=armatures[0];assert len(arm.data.bones)>=18
meshes=[o for o in scene.objects if o.type=='MESH' and any(m.type=='ARMATURE' and m.object==arm for m in o.modifiers)]
assert len(meshes)>=14,'Imported meshes must remain skinned'
def wrist():
    bpy.context.view_layer.update()
    bone=arm.pose.bones.get('R_wrist')
    assert bone is not None
    return arm.matrix_world @ bone.head
scene.frame_set(0);first=wrist().copy()
scene.frame_set(135);later=wrist().copy()
assert (later-first).length>.25,'Imported animation must actually move wrist'

def mat(name,color,metal,rough):
    m=bpy.data.materials.new(name);m.diffuse_color=(*color,1);m.use_nodes=True
    p=m.node_tree.nodes.get('Principled BSDF')
    p.inputs['Base Color'].default_value=(*color,1)
    p.inputs['Metallic'].default_value=metal;p.inputs['Roughness'].default_value=rough
    return m
stone=mat('Vault basalt',(.04,.055,.075),.2,.7)
steel=mat('Structural steel',(.12,.15,.18),.55,.42)
def cube(name,location,size,material,bevel=.025):
    bpy.ops.mesh.primitive_cube_add(size=1,location=location);o=bpy.context.object;o.name=name;o.dimensions=size
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True);o.data.materials.append(material)
    m=o.modifiers.new('Rounded edges','BEVEL');m.width=bevel;m.segments=3
    o.modifiers.new('Weighted normals','WEIGHTED_NORMAL')
    return o
cube('Floor',(0,2,-.08),(12,16,.16),stone)
for y in (1.8,4.4,7):
    for x in (-2.35,2.35):
        cube('Column',(x,y,1.85),(.42,.42,3.7),stone)
        cube('Plinth',(x,y,.18),(.64,.64,.36),steel)
        cube('Capital',(x,y,3.65),(.68,.68,.24),steel)
        cube('Lintel',(0,y,3.85),(5.1,.32,.28),steel)
cube('Rear wall',(0,9,2.4),(12,.22,4.8),stone)
def camera(name,loc,target,lens):
    d=bpy.data.cameras.new(name);o=bpy.data.objects.new(name,d);scene.collection.objects.link(o)
    o.location=loc;o.rotation_euler=(Vector(target)-o.location).to_track_quat('-Z','Y').to_euler();d.lens=lens
    return o
camera('SKELL_WIDE',(-1.7,-5.5,1.6),(0,0,1.35),42)
camera('SKELL_MEDIUM',(1.2,-3.7,1.95),(0,0,1.6),48)
camera('SKELL_CLOSE',(-.5,-2.9,2.1),(.05,0,1.95),55)
camera('SKELL_DETAIL',(.5,-2.2,2.2),(0,0,2.15),70)
def light(name,loc,target,power,color,size):
    d=bpy.data.lights.new(name,'AREA');d.energy=power;d.color=color;d.shape='DISK';d.size=size
    o=bpy.data.objects.new(name,d);scene.collection.objects.link(o);o.location=loc
    o.rotation_euler=(Vector(target)-o.location).to_track_quat('-Z','Y').to_euler()
light('Key',(2.1,-3.4,4.1),(0,0,1.7),700,(1,.78,.55),3)
light('Rim',(-3,1.8,2.8),(0,0,1.8),900,(.25,.55,1),2)
light('Fill',(-1.8,-3.1,2),(0,0,1.7),150,(.42,.54,.74),4)
world=bpy.data.worlds.new('Vault ambience');world.use_nodes=True;world.node_tree.nodes.get('Background').inputs[0].default_value=(.015,.022,.035,1);scene.world=world
scene.render.engine='CYCLES';scene.cycles.samples=16;scene.render.resolution_x=1280;scene.render.resolution_y=720;scene.render.resolution_percentage=100
scene.camera=bpy.data.objects['SKELL_WIDE']
for i,name in enumerate(('approach','recognition','release')):
    scene.frame_start=i*90;scene.frame_end=i*90+89;scene.frame_set(scene.frame_start)
    bpy.ops.wm.save_as_mainfile(filepath=str(dest/('sentinel-'+name+'.blend')))
(dest/'blender-import.json').write_text(json.dumps({'bones':len(arm.data.bones),'skinned_meshes':len(meshes),'wrist_displacement':(later-first).length,'templates':3},indent=2))
