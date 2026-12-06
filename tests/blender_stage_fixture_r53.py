"""Original synthetic cinematic fixture. Run only in trusted Blender test setup."""
import sys
import math
from pathlib import Path
import bpy
from mathutils import Vector


def aim(obj, target):
    obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()


def material(name,color,metal=0.,rough=.5,emission=0.):
    mat=bpy.data.materials.new(name)
    mat.diffuse_color=(*color,1.)
    mat.use_nodes=True
    shader=mat.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value=(*color,1.)
    shader.inputs['Metallic'].default_value=metal
    shader.inputs['Roughness'].default_value=rough
    if emission:
        shader.inputs['Emission Color'].default_value=(*color,1.)
        shader.inputs['Emission Strength'].default_value=emission
    return mat


def cube(name,location,scale,mat,bevel=0.):
    bpy.ops.mesh.primitive_cube_add(size=1,location=location)
    obj=bpy.context.object;obj.name=name;obj.dimensions=scale
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    obj.data.materials.append(mat)
    if bevel:
        mod=obj.modifiers.new('Soft machined edges','BEVEL');mod.width=bevel;mod.segments=3
        obj.modifiers.new('Weighted normals','WEIGHTED_NORMAL')
    return obj


def area(name,location,target,energy,color,size):
    data=bpy.data.lights.new(name,'AREA');data.energy=energy;data.color=color;data.shape='DISK';data.size=size
    obj=bpy.data.objects.new(name,data);bpy.context.collection.objects.link(obj);obj.location=location;aim(obj,target)


def camera(name,location,target,lens):
    data=bpy.data.cameras.new(name);data.lens=lens
    obj=bpy.data.objects.new(name,data);bpy.context.collection.objects.link(obj);obj.location=location;aim(obj,target)
    return obj


def main(path):
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    scene=bpy.context.scene;scene.frame_start=1;scene.frame_end=24
    scene.cycles.samples=4
    scene.world.color=(.035,.035,.035)
    scene.world.use_nodes=True
    scene.world.node_tree.nodes.get('Background').inputs['Color'].default_value=(.018,.024,.035,1.)
    scene.world.node_tree.nodes.get('Background').inputs['Strength'].default_value=.3
    floor=material('Graphite floor',(.075,.085,.09),.15,.36)
    wall=material('Dark slate',(.035,.045,.052),.1,.62)
    metal=material('Machined silver',(.48,.56,.58),.82,.24)
    core=material('Oxidized green',(.12,.32,.16),.4,.3)
    glow=material('Acid signal',(.16,.8,.08),.1,.3,2.)
    cube('Floor',(0,0,-.16),(16,18,.3),floor)
    cube('Rear wall',(0,4,2.8),(14,.3,6),wall)
    for x in (-3.8,3.8):
        for y in (-1.,1.6,3.7):
            cube('Corridor column',(x,y,2.0),(.36,.5,4.),wall,.04)
            cube('Vertical light',(x,y-.27,2.05),(.08,.05,3.2),glow,.02)
    cube('Plinth',(0,0,.22),(2.3,2.3,.44),metal,.09)
    cube('Plinth signal',(0,-1.17,.25),(1.8,.04,.065),glow)
    bpy.ops.mesh.primitive_torus_add(major_segments=48,minor_segments=12,major_radius=.79,minor_radius=.16,
                                    location=(0,0,1.48),rotation=(math.pi/2,0,0))
    ring=bpy.context.object;ring.name='Suspended ring';ring.data.materials.append(metal)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2,radius=.55,location=(0,0,1.48))
    obj=bpy.context.object;obj.name='Faceted core';obj.data.materials.append(core)
    for frame,angle in ((1,0.),(24,1.15)):
        ring.rotation_euler.z=angle;ring.keyframe_insert(data_path='rotation_euler',frame=frame)
        obj.rotation_euler.z=angle;obj.rotation_euler.x=angle*.6;obj.keyframe_insert(data_path='rotation_euler',frame=frame)
    area('Key',(2,-4,5),(0,0,1.2),900,(.82,.92,1.),4.)
    area('Green rim',(-3,1,3.8),(0,0,1.4),1100,(.28,1.,.38),2.)
    area('Fill',(0,3,5),(0,0,1.),500,(.5,.65,1.),3.)
    c=camera('SKELL_WIDE',(5,-8,3.4),(0,0,1.3),38)
    for frame,loc in ((1,(5,-8,3.4)),(24,(4.2,-7.8,3.2))):
        c.location=loc;aim(c,(0,0,1.3));c.keyframe_insert(data_path='location',frame=frame);c.keyframe_insert(data_path='rotation_euler',frame=frame)
    camera('SKELL_WIDE_2',(-5.5,-6.8,2.8),(0,0,1.3),43)
    camera('SKELL_MEDIUM',(2.6,-5.5,2.5),(0,0,1.45),48)
    camera('SKELL_CLOSE',(1.9,-3.8,2.2),(0,0,1.5),55)
    camera('SKELL_DETAIL',(1.2,-2.7,1.9),(0,0,1.55),65)
    scene.camera=c;scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(path))


if __name__=='__main__':
    main(Path(sys.argv[sys.argv.index('--')+1]))
