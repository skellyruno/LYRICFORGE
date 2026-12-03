"""Original Skell Motion Blender asset. Run only with a trusted local Blender 4.5+.
Usage: blender -b -t 4 --python-exit-code 1 -P crypt_relic.py -- OUTPUT_DIR
Builds an editable animated .blend and review PNG; never overwrites output.
"""
import bpy
import math
import sys
from pathlib import Path
from mathutils import Vector

OUT = Path(sys.argv[sys.argv.index('--')+1]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
for name in ('crypt-relic.blend', 'crypt-relic.png'):
    if (OUT/name).exists(): raise FileExistsError(OUT/name)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

def material(name, color, metal, rough, noise=0., emission=0.):
    m=bpy.data.materials.new(name);m.diffuse_color=(*color,1);m.use_nodes=True
    n=m.node_tree.nodes; p=n.get('Principled BSDF'); p.inputs['Base Color'].default_value=(*color,1)
    p.inputs['Metallic'].default_value=metal;p.inputs['Roughness'].default_value=rough
    if emission:
        p.inputs['Emission Color'].default_value=(*color,1);p.inputs['Emission Strength'].default_value=emission
    if noise:
        tex=n.new('ShaderNodeTexNoise');tex.inputs['Scale'].default_value=48;tex.inputs['Detail'].default_value=3
        bump=n.new('ShaderNodeBump');bump.inputs['Strength'].default_value=noise;bump.inputs['Distance'].default_value=.035
        m.node_tree.links.new(tex.outputs['Fac'],bump.inputs['Height']);m.node_tree.links.new(bump.outputs['Normal'],p.inputs['Normal'])
    return m
bone=material('Fossil ceramic / aged ivory',(.27,.25,.21),.25,.35,.11)
metal=material('Machined blackened titanium',(.035,.048,.045),.86,.24,.14)
trim=material('Weathered silver',(.27,.32,.30),.91,.28,.13)
stone=material('Wet basalt',(.023,.030,.028),.08,.49,.15)
green=material('Emerald discharge',(.018,.54,.065),.18,.25,emission=2.0)
black=material('Socket darkness',(.003,.008,.006),.0,.85)

def finish(o, name, mat, smooth=True):
    o.name=name
    if mat:o.data.materials.append(mat)
    if smooth:
        for p in o.data.polygons:p.use_smooth=True
    return o

def uv(name,loc,scale,mat=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48,ring_count=32,location=loc)
    o=bpy.context.object;o.scale=scale;bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    return finish(o,name,mat)

def bevel(o,width=.045,segments=3):
    m=o.modifiers.new('Soft machined edges','BEVEL');m.width=width;m.segments=segments
    m=o.modifiers.new('Weighted normals','WEIGHTED_NORMAL');m.keep_sharp=True
    return o

def cube(name,loc,scale,mat,edge=.05):
    bpy.ops.mesh.primitive_cube_add(size=2,location=loc);o=bpy.context.object;o.scale=scale
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True);finish(o,name,mat,False);return bevel(o,edge)

def cyl(name,loc,r,depth,mat,rot=(0,0,0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=96,radius=r,depth=depth,location=loc,rotation=rot)
    return bevel(finish(bpy.context.object,name,mat),.028)

def ring(name,loc,r,tube,mat,rot=(math.pi/2,0,0)):
    bpy.ops.mesh.primitive_torus_add(major_segments=96,minor_segments=12,location=loc,rotation=rot,major_radius=r,minor_radius=tube)
    return finish(bpy.context.object,name,mat)

def carve(o,cut):
    bpy.context.view_layer.objects.active=o
    m=o.modifiers.new('Carved cavity','BOOLEAN');m.operation='DIFFERENCE';m.solver='EXACT';m.object=cut
    bpy.ops.object.modifier_apply(modifier=m.name);bpy.data.objects.remove(cut,do_unlink=True)

# Integrated sculpted ceramic skull relief, face toward -Y.
def merge_sculpt(name, parts, mat):
    bpy.ops.object.select_all(action='DESELECT')
    for part in parts:part.select_set(True)
    bpy.context.view_layer.objects.active=parts[0]
    bpy.ops.object.join();o=bpy.context.object;o.name=name
    m=o.modifiers.new('Unified sculpt surface','REMESH');m.mode='VOXEL';m.voxel_size=.027;m.use_smooth_shade=True
    bpy.ops.object.modifier_apply(modifier=m.name)
    m=o.modifiers.new('Sculpt polish','SMOOTH');m.factor=.7;m.iterations=5
    bpy.ops.object.modifier_apply(modifier=m.name)
    o.data.materials.clear();o.data.materials.append(mat)
    for f in o.data.polygons:f.use_smooth=True
    return o
parts=[uv('Cranium volume',(0,.035,2.86),(.89,.64,.91)),uv('Face volume',(0,-.19,2.38),(.66,.43,.59)),uv('Maxilla volume',(0,-.30,2.12),(.53,.37,.29))]
for side in (-1,1):
    cheek=uv('Zygomatic volume',(side*.56,-.27,2.40),(.28,.30,.235));cheek.rotation_euler.y=side*.35;parts.append(cheek)
    brow=uv('Supraorbital volume',(side*.38,-.42,2.98),(.38,.21,.15));brow.rotation_euler.y=side*.19;parts.append(brow)
head=merge_sculpt('Sculpted relic cranium',parts,bone)
for side in (-1,1):
    cut=uv('Orbital cutter',(side*.38,-.53,2.78),(.335,.46,.245));cut.rotation_euler.y=side*.16;carve(head,cut)
    uv('Deep orbital shadow',(side*.38,-.14,2.78),(.27,.10,.19),black)
    eye=uv('Eye discharge',(side*.38,-.24,2.76),(.10,.05,.026),green);eye.rotation_euler.y=side*.15
    # Temple armor is integrated into the mechanical silhouette rather than detached cheek bars.
    rail=ring('Temple armor',(side*.82,.03,2.73),.25,.045,trim,(0,math.pi/2,0))
    cyl('Temple fastener',(side*.84,.03,2.73),.11,.09,metal,(0,math.pi/2,0))
for side in (-1,1):
    cut=uv('Nasal lobe',(side*.065,-.55,2.39),(.09,.36,.22));cut.rotation_euler.y=side*.15;carve(head,cut)
uv('Nasal shadow',(0,-.21,2.38),(.11,.065,.17),black)
# Smooth only the carved edges; preserve the sculpted contours.
bevel(head,.018,2)
parts=[uv('Chin volume',(0,-.21,1.67),(.53,.35,.20))]
for side in (-1,1):
    o=uv('Mandibular volume',(side*.43,-.03,1.90),(.16,.28,.44));o.rotation_euler.y=-side*.38;parts.append(o)
mandible=merge_sculpt('Sculpted mandible',parts,bone)
uv('Mouth shadow',(0,-.38,1.90),(.46,.15,.13),black)
teeth=material('Worn dental ceramic',(.36,.32,.25),.19,.39,.1)
for row,z in [('Upper',2.00),('Lower',1.80)]:
    for i in range(8):
        x=(i-3.5)*.123;y=-.615+abs(x)*.30
        size=.043 if i in (0,7) else .052
        tooth=cube(f'{row} ceramic tooth {i+1}',(x,y,z+abs(x)*.025),(size,.069,.080 if row=='Upper' else .061),teeth,.024)
        tooth.rotation_euler.z=-x*.3
# Backlit, mechanical halo and a plinth with layered metal/stone surfaces.
for r,tube,m in [(1.55,.045,trim),(1.69,.08,metal),(1.82,.022,green),(2.04,.035,metal)]:ring('Relic halo',(0,.38,2.65),r,tube,m)
for i in range(24):
    a=i*math.tau/24;r=1.93
    marker=cube('Halo engraved marker',(r*math.sin(a),.35,2.65+r*math.cos(a)),(.022,.033,.088 if i%6 else .15),green if i%6==0 else trim,.008)
    marker.rotation_euler.y=a
rotor=bpy.data.objects.new('Orbit / animated',None);sc.collection.objects.link(rotor);rotor.location=(0,.10,2.65)
for i in range(3):
    a=i*math.tau/3;o=cyl('Orbital node',(2.12*math.sin(a),.1,2.65+2.12*math.cos(a)),.11,.17,green,(math.pi/2,0,0));mw=o.matrix_world.copy();o.parent=rotor;o.matrix_world=mw
for f,a in [(1,0),(97,math.tau)]:rotor.rotation_euler.y=a;rotor.keyframe_insert(data_path='rotation_euler',frame=f)
for fcu in rotor.animation_data.action.fcurves:
    for k in fcu.keyframe_points:k.interpolation='LINEAR'
cyl('Basalt foundation',(0,.10,.18),1.75,.36,stone)
cyl('Lower titanium band',(0,.10,.43),1.44,.16,metal)
ring('Base inlay',(0,.10,.51),1.33,.018,green,(0,0,0))
cyl('Ceramic stand',(0,.10,.72),.76,.42,stone)
# Architecture: perspective, depth and visual rhythm, no external assets.
cube('Floor',(0,2,-.24),(11,16,.20),stone,.02)
for side in (-1,1):
    for i in range(5):
        x=side*(3.9+i*.18);y=2+i*2.9
        cube('Basalt pier',(x,y,2.75),(.60,.65,2.75),stone,.10)
        cube('Pier silver edge',(x-side*.58,y-.59,2.78),(.035,.045,2.60),trim,.015)
        cube('Pier guide light',(x-side*.64,y-.64,1.20),(.025,.035,.55),green,.009)
for i in range(4):
    cube('Distant lintel',(0,3+i*3,5.5),(4.9,.35,.18),stone,.10)
# Lighting with shaped reflections and subdued green practicals.
def aim(o,target):o.rotation_euler=(Vector(target)-o.location).to_track_quat('-Z','Y').to_euler()
def light(name,kind,loc,color,power,size=1,target=(0,0,2.5)):
    d=bpy.data.lights.new(name,kind);d.color=color;d.energy=power
    if kind=='AREA':d.shape='DISK';d.size=size
    else:d.shadow_soft_size=size
    o=bpy.data.objects.new(name,d);sc.collection.objects.link(o);o.location=loc;aim(o,target);return o
light('Warm soft key','AREA',(-3.6,-5.5,6.6),(1,.76,.50),920,4.0)
light('Cool edge','AREA',(3.5,1.8,4.6),(.54,.83,1),800,3.0)
light('Emerald rim','AREA',(0,1.2,2.8),(.09,1,.23),260,2)
light('Face fill','AREA',(1,-4,2.8),(.59,.75,.68),110,3)
for x in (-.39,.39):light('Orbital emission','POINT',(x,-.36,2.75),(.08,1,.15),2,.13)
# Dark environment with a restrained glow in the compositing pass.
sc.world=bpy.data.worlds.new('Crypt ambient');sc.world.use_nodes=True;sc.world.node_tree.nodes['Background'].inputs[0].default_value=(.045,.065,.055,1);sc.world.node_tree.nodes['Background'].inputs[1].default_value=.15
cam=bpy.data.cameras.new('Crypt lens');o=bpy.data.objects.new('Crypt camera',cam);sc.collection.objects.link(o);sc.camera=o;cam.lens=43
for frame,loc in [(1,(3.1,-10.8,3.8)),(97,(-2.7,-10.4,3.4))]:
    o.location=loc;aim(o,(0,0,2.50));o.keyframe_insert(data_path='location',frame=frame);o.keyframe_insert(data_path='rotation_euler',frame=frame)
sc.frame_start=1;sc.frame_end=96;sc.render.fps=24;sc.frame_set(36)
sc.render.engine='CYCLES';sc.cycles.samples=24;sc.cycles.use_denoising=True;sc.render.resolution_x=960;sc.render.resolution_y=540;sc.render.resolution_percentage=100
sc.view_settings.view_transform='AgX';sc.view_settings.look='AgX - Medium High Contrast'
sc.use_nodes=True;n=sc.node_tree.nodes;n.clear();a=n.new('CompositorNodeRLayers');g=n.new('CompositorNodeGlare');g.glare_type='FOG_GLOW';g.quality='MEDIUM';g.threshold=1.6;g.size=7;b=n.new('CompositorNodeComposite');sc.node_tree.links.new(a.outputs['Image'],g.inputs['Image']);sc.node_tree.links.new(g.outputs['Image'],b.inputs['Image'])
sc.render.image_settings.file_format='PNG';sc.render.filepath=str(OUT/'crypt-relic.png')
bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'crypt-relic.blend'));bpy.ops.render.render(write_still=True)
print('SKELL_RELIC_OK',len(sc.objects),sc.frame_start,sc.frame_end)
