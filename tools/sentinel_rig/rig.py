"""Sentinel R39: authored weighted triangle mesh and reusable FK animation.
Y-up, Z-forward, metres. Asset authoring is offline and optional (numpy/skimage).
"""
import json, struct, math
from pathlib import Path
import numpy as np
from skimage.measure import marching_cubes
from studio_rig_motion import plant_feet

BONES=[('root',-1,(0,0,0)),('pelvis',0,(0,1.05,0)),('spine',1,(0,1.38,0)),('chest',2,(0,1.72,0)),('neck',3,(0,1.99,0)),('head',4,(0,2.11,0))]
for side,sgn in [('L',-1),('R',1)]:
    i=len(BONES)
    BONES += [(side+'_shoulder',3,(sgn*.31,1.84,0)),(side+'_elbow',i,(sgn*.52,1.46,.015)),(side+'_wrist',i+1,(sgn*.64,1.12,.035)),(side+'_thigh',1,(sgn*.19,1.04,0)),(side+'_knee',i+3,(sgn*.21,.55,.015)),(side+'_ankle',i+4,(sgn*.21,.13,.015))]
NAMES={n:i for i,(n,_,_) in enumerate(BONES)}
REST=np.array([p for _,_,p in BONES],np.float32)

def ell(p,c,r):
    q=(p-np.array(c))/np.array(r);return (np.linalg.norm(q,axis=-1)-1)*min(r)
def capsule(p,a,b,ra,rb=None):
    a,b=np.array(a),np.array(b);d=b-a;t=np.clip(np.sum((p-a)*d,axis=-1)/np.dot(d,d),0,1)
    return np.linalg.norm(p-a-t[...,None]*d,axis=-1)-(ra if rb is None else ra+(rb-ra)*t)
def smin(a,b,k=.05):
    h=np.clip(.5+.5*(b-a)/k,0,1);return b*(1-h)+a*h-k*h*(1-h)
def field_mesh(name,field,bounds,step,material,weights,colors=None):
    axes=[np.linspace(a,b,round((b-a)/step)+1,dtype=np.float32) for a,b in bounds]
    p=np.stack(np.meshgrid(*axes,indexing='ij'),axis=-1);v=field(p).astype(np.float32)
    spacing=[float(a[1]-a[0]) for a in axes];verts,faces,_,_=marching_cubes(v,0,spacing=spacing,gradient_direction='ascent',allow_degenerate=False)
    verts=(verts+np.array([a[0] for a in axes])).astype(np.float32);faces=faces.astype(np.uint32)
    # Correct orientation from signed volume, then calculate vertex normals.
    tri=verts[faces];vol=np.sum(np.einsum('ij,ij->i',tri[:,0],np.cross(tri[:,1],tri[:,2])))
    if vol<0:faces=faces[:,::-1].copy()
    n=normals(verts,faces);j,w=weights(verts)
    col=colors(verts) if colors else np.ones((len(verts),3),np.float32)
    return dict(name=name,vertices=verts,faces=faces,normals=n,joints=j,weights=w,colors=np.clip(col,0,1).astype(np.float32),material=material)
def normals(v,f):
    tri=v[f];q=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);n=np.zeros_like(v)
    for i in range(3):np.add.at(n,f[:,i],q)
    return n/np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-10)
def rigid(b):
    def f(v):
        j=np.zeros((len(v),4),np.uint16);w=np.zeros((len(v),4),np.float32);j[:,0]=NAMES[b];w[:,0]=1;return j,w
    return f

def blend(segments,scale=.115):
    # Segment distances yield normalized smooth weights around shoulders, elbows and hips.
    def f(v):
        d=[];ids=[]
        for b,a,z in segments:
            a=np.array(a);z=np.array(z);d0=z-a;t=np.clip(np.sum((v-a)*d0,axis=1)/max(1e-8,np.dot(d0,d0)),0,1)
            d.append(np.sum((v-a-t[:,None]*d0)**2,axis=1));ids.append(NAMES[b])
        d=np.stack(d,axis=1);order=np.argsort(d,axis=1)[:,:4];ds=np.take_along_axis(d,order,axis=1);w=np.exp(-(ds-ds[:,:1])/(scale*scale));w/=w.sum(1,keepdims=True)
        j=np.array(ids,np.uint16)[order]
        if j.shape[1]<4:
            j=np.pad(j,((0,0),(0,4-j.shape[1])));w=np.pad(w,((0,0),(0,4-w.shape[1])))
        return j,w.astype(np.float32)
    return f

def make_character():
    cloth={'color':[.009,.013,.019],'metallic':.0,'roughness':.94};metal={'color':[.23,.27,.30],'metallic':.72,'roughness':.48};black={'color':[.008,.011,.015],'metallic':.05,'roughness':.82};brass={'color':[.25,.16,.055],'metallic':.68,'roughness':.48}
    def weave(v):
        x,y,z=v.T;f=.78+.12*np.sin(100*x)*np.sin(118*y)+.08*np.sin(24*y+12*x)+.04*np.sin(170*z);return np.repeat(f[:,None],3,1)
    def mask_parts(p):
        q=p-[0,2.22,.012];x,y,z=np.moveaxis(q,-1,0);a=q.copy();a[...,0]=abs(x)
        dome=ell(q,(0,.06,.018),(.262,.302,.223));jaw=ell(q,(0,-.19,.065),(.202,.163,.166));cheek=ell(a,(.181,-.078,.109),(.084,.075,.097));brow=ell(a,(.108,.085,.143),(.127,.046,.080));d=smin(smin(dome,jaw,.04),smin(cheek,brow,.025),.025)
        eyes=ell(a,(.108,.022,.197),(.097,.087,.123));nose=ell(np.stack([x*(1.2+np.clip(y+.06,-.08,.08)*3),y,z],-1),(0,-.084,.232),(.057,.079,.10));mouth=ell(q,(0,-.193,.208),(.151,.044,.084));return d,-np.minimum(eyes,np.minimum(nose,mouth))
    def mask(p):
        a,b=mask_parts(p);return np.maximum(a,b)
    def hood(p):
        q=p-[0,2.23,-.02];x,y,z=np.moveaxis(q,-1,0);outer=ell(q,(0,.025,-.035),(.353,.432,.291));inner=ell(q,(0,-.026,.17),(.294,.348,.29));fold=.004*np.cos(24*x+6*y)*np.sin(13*y)+.002*np.sin(47*x+9*z);return np.maximum(outer+fold,-inner)
    def coat(p):
        x,y,z=np.moveaxis(p,-1,0);w=.235+.125*np.clip((y-1.1)/.70,0,1);w+=.07*np.clip((1.35-y)/.5,0,1)
        d=np.maximum((np.sqrt((x/w)**2+((z+.015)/.195)**2)-1)*.16,np.maximum(.90-y,y-1.94));d=smin(d,ell(p,(0,1.78,-.01),(.37,.19,.205)),.045)
        for s in (-1,1):
            arm=smin(capsule(p,(s*.28,1.84,0),(s*.52,1.46,.015),.131,.104),capsule(p,(s*.52,1.46,.015),(s*.64,1.13,.035),.106,.075),.046);d=smin(d,arm,.075)
        folds=.005*np.sin(31*x+5*y)*np.cos(10*y)+.003*np.sin(58*z+17*y);return d+folds
    seg=[('pelvis',(0,1.05,0),(0,1.25,0)),('spine',(0,1.25,0),(0,1.59,0)),('chest',(0,1.59,0),(0,1.91,0))]
    for s in ('L','R'):
        for a,b in [('shoulder','elbow'),('elbow','wrist')]:seg.append((s+'_'+a,REST[NAMES[s+'_'+a]],REST[NAMES[s+'_'+b]]))
    meshes=[field_mesh('weighted hood',hood,[(-.39,.39),(1.77,2.71),(-.39,.39)],.012,cloth,rigid('head'),weave),field_mesh('carved mask',mask,[(-.32,.32),(1.84,2.59),(-.28,.36)],.009,metal,rigid('head'),lambda v:np.repeat((.87+.10*np.sin(84*v[:,0]+40*v[:,1]))[:,None],3,1)),field_mesh('weighted folded coat and sleeves',coat,[(-.79,.79),(.80,2.03),(-.30,.31)],.015,cloth,blend(seg),weave)]
    for s,sign in [('L',-1),('R',1)]:
        hip,knee,ank=[REST[NAMES[s+'_'+b]] for b in ('thigh','knee','ankle')]
        def pants(p,hip=hip,knee=knee,ank=ank):return smin(capsule(p,hip,knee,.125,.105),capsule(p,knee,ank,.116,.089),.055)+.004*np.sin(p[...,0]*40+p[...,1]*29)
        meshes.append(field_mesh(s+' trousers',pants,[(sign*.2-.19,sign*.2+.19),(.02,1.25),(-.23,.23)],.014,cloth,blend([(s+'_thigh',hip,knee),(s+'_knee',knee,ank),(s+'_ankle',ank,ank+[0,-.07,.1])],.12),weave))
        def boot(p,sign=sign):return smin(ell(p,(sign*.21,.105,.095),(.115,.105,.227)),ell(p,(sign*.21,.19,.02),(.107,.17,.126)),.035)
        meshes.append(field_mesh(s+' boot',boot,[(sign*.21-.14,sign*.21+.14),(-.02,.38),(-.15,.36)],.014,black,rigid(s+'_ankle')))
        def glove(p,sign=sign):
            d=ell(p,(sign*.65,1.072,.05),(.073,.099,.049));d=smin(d,capsule(p,(sign*.612,1.10,.052),(sign*.575,1.04,.091),.026,.02),.018)
            for i in range(4):d=smin(d,capsule(p,(sign*(.615+i*.023),1.04,.055),(sign*(.62+i*.021),.962+.009*abs(i-1),.076),.017,.013),.010)
            return d
        meshes.append(field_mesh(s+' articulated glove',glove,[(sign*.65-.11,sign*.65+.11),(.92,1.19),(-.03,.16)],.009,black,rigid(s+'_wrist')))
    def teeth(p):
        q=p-[0,2.027,.174];x,y,z=np.moveaxis(q,-1,0);xx=(x+.144)%.036-.018
        return np.maximum(ell(np.stack([xx,y,z],-1),(0,0,0),(.014,.023,.028)),abs(x)-.142)
    meshes.append(field_mesh('individual teeth',teeth,[(-.17,.17),(1.99,2.065),(.135,.215)],.006,metal,rigid('head')))
    # Trim and fastening, not baked into the mesh shading.
    def clasp(p):return ell(p,(0,1.52,.194),(.082,.072,.022))
    meshes.append(field_mesh('engraved clasp',clasp,[(-.10,.10),(1.42,1.62),(.16,.23)],.007,brass,rigid('spine')))
    # Split actual carved cavity triangles into a light-absorbing material.
    mask_mesh=meshes[1];centers=mask_mesh['vertices'][mask_mesh['faces']].mean(axis=1)
    shell,cut=mask_parts(centers);cavity=cut>shell+.004
    def subset(mesh,faces,name,mat):
        used,remap=np.unique(faces.ravel(),return_inverse=True)
        out={k:v[used].copy() for k,v in mesh.items() if isinstance(v,np.ndarray) and k!='faces'}
        out.update(name=name,faces=remap.reshape(-1,3).astype(np.uint32),material=mat);return out
    meshes[1]=subset(mask_mesh,mask_mesh['faces'][~cavity],'carved steel mask',metal)
    meshes.append(subset(mask_mesh,mask_mesh['faces'][cavity],'recessed carbon cavities',black))
    # Hooded coat overlap, seam strips and split tails use weighted geometry.
    def trim(p):
        x,y,z=np.moveaxis(p,-1,0);a=np.abs(x);d=capsule(p,(-.18,1.86,.145),(-.055,1.36,.19),.019,.015);d=np.minimum(d,capsule(p,(.18,1.86,.145),(.055,1.36,.19),.019,.015));d=np.minimum(d,capsule(p,(-.29,1.20,.115),(.29,1.20,.115),.018));return d
    meshes.append(field_mesh('raised collar seams',trim,[(-.33,.33),(1.15,1.91),(.07,.22)],.007,black,blend(seg)))
    def tails(p):
        x,y,z=np.moveaxis(p,-1,0);w=.24+.085*np.clip((1.18-y)/.52,0,1);r=np.sqrt((x/w)**2+((z+.008)/.195)**2)
        d=np.maximum(np.abs(r-1)*.14-.017,np.maximum(.57-y,y-1.16));d=np.maximum(d,.055-np.abs(x)+(np.clip((1.-y)/.43,0,1)*.04));return d+.003*np.sin(36*x+12*y)
    meshes.append(field_mesh('split weighted coat tails',tails,[(-.37,.37),(.52,1.20),(-.25,.25)],.011,cloth,blend([('pelvis',(0,1.05,0),(0,1.15,0)),('L_thigh',REST[NAMES['L_thigh']],REST[NAMES['L_knee']]),('R_thigh',REST[NAMES['R_thigh']],REST[NAMES['R_knee']])],.14),weave))
    # Slightly reduce head proportions around its pivot, retaining the same rig.
    for m in meshes:
        if m['name'] in ('weighted hood','carved steel mask','recessed carbon cavities','individual teeth'):
            m['vertices']=(REST[NAMES['head']]+(m['vertices']-REST[NAMES['head']])*.91).astype(np.float32)
    return meshes

def qaxis(axis,deg):
    a=np.deg2rad(deg)*.5;v=np.zeros(4);v[axis]=np.sin(a);v[3]=np.cos(a);return v

def qmul(a,b):
    x,y,z,w=a;u,v,s,t=b;return np.array([w*u+x*t+y*s-z*v,w*v-x*s+y*t+z*u,w*s+x*v-y*u+z*t,w*t-x*u-y*v-z*s])
def rot(q):
    x,y,z,w=q;return np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]],np.float32)
def pose(t, *, foot_lock=True):
    # One continuous performance clock, no reset at editorial cuts.
    t=float(np.clip(t,0,9));p=np.clip((t-1.2)/3.2,0,1);p=p*p*(3-2*p);r=np.clip((t-6.1)/2.4,0,1);r=r*r*(3-2*r)
    angles={'pelvis':(0,2*np.sin(t*.6),0),'spine':(-2*p,3*np.sin(t*.65),0),'chest':(3*p,6*p-6*r,-2*p),'neck':(4*p-6*r,0,0),'head':(9*p-16*r,-12+19*p-5*r,2*np.sin(t*.7)),
            'R_shoulder':(-48*p+19*r, -9*p,-15*p),'R_elbow':(-71*p+31*r,0,0),'R_wrist':(12*p,12*p,-7*p),'L_shoulder':(-9*p,0,5*p),'L_elbow':(-18*p,0,0),'L_wrist':(0,0,5*np.sin(t*.5))}
    qs=[]
    for n,_,_ in BONES:
        x,y,z=angles.get(n,(0,0,0));qs.append(qmul(qaxis(2,z),qmul(qaxis(1,y),qaxis(0,x))))
    q=np.asarray(qs,np.float32)
    if foot_lock:
        contacts=[(NAMES[s+'_thigh'],NAMES[s+'_knee'],NAMES[s+'_ankle'],REST[NAMES[s+'_ankle']],[0,0,1],[0,0,0,1]) for s in ('L','R')]
        q,errors=plant_feet(q,REST,[p for _,p,_ in BONES],contacts)
        if max(errors)>0.001:raise ValueError('Authored stationary pose exceeds planted contact reach')
    return q

def transforms(q):
    mats=[];world=[]
    for i,(_,parent,_) in enumerate(BONES):
        local=np.eye(4,dtype=np.float32);local[:3,:3]=rot(q[i]);local[:3,3]=REST[i] if parent<0 else REST[i]-REST[parent];m=local if parent<0 else world[parent]@local;world.append(m);inv=np.eye(4,dtype=np.float32);inv[:3,3]=-REST[i];mats.append(m@inv)
    return np.array(mats),np.array(world)
def deform(mesh,mat):
    j,w=mesh['joints'],mesh['weights'];v,n=mesh['vertices'],mesh['normals'];out=np.zeros_like(v);norm=np.zeros_like(n)
    for k in range(j.shape[1]):
        m=mat[j[:,k]];out+=w[:,k,None]*(np.einsum('nij,nj->ni',m[:,:3,:3],v)+m[:,:3,3]);norm+=w[:,k,None]*np.einsum('nij,nj->ni',m[:,:3,:3],n)
    norm/=np.maximum(np.linalg.norm(norm,axis=1,keepdims=True),1e-8);return out,norm

def export_glb(meshes,path):
    # Standard glTF skin with inverse bind matrices, normalized weights and quaternion animation.
    binary=bytearray();views=[];acc=[]
    def add(a,typ,component,target=None,bounds=False):
        a=np.ascontiguousarray(a);off=len(binary);binary.extend(a.tobytes());binary.extend(b'\0'*((-len(binary))%4));v=dict(buffer=0,byteOffset=off,byteLength=a.nbytes)
        if target:v['target']=target
        views.append(v);r=dict(bufferView=len(views)-1,componentType=component,count=len(a),type=typ)
        # glTF accessor bounds are arrays even for SCALAR animation inputs.
        if bounds:r.update(min=np.atleast_1d(a.min(0)).tolist(),max=np.atleast_1d(a.max(0)).tolist())
        acc.append(r);return len(acc)-1
    nodes=[];materials=[];gmeshes=[]
    for i,(name,parent,_) in enumerate(BONES):nodes.append(dict(name=name,translation=(REST[i] if parent<0 else REST[i]-REST[parent]).tolist(),children=[k for k,(_,p,_) in enumerate(BONES) if p==i]))
    for node in nodes:
        if not node['children']:del node['children']
    inv=np.repeat(np.eye(4,dtype=np.float32)[None],len(BONES),0);inv[:,:3,3]=-REST;ibm=add(inv.transpose(0,2,1),'MAT4',5126)
    for m in meshes:
        mat=m['material'];materials.append(dict(name=m['name'],pbrMetallicRoughness=dict(baseColorFactor=[*mat['color'],1],metallicFactor=mat['metallic'],roughnessFactor=mat['roughness'])))
        attributes={k:add(m[k0],typ,co,34962,k=='POSITION') for k,k0,typ,co in [('POSITION','vertices','VEC3',5126),('NORMAL','normals','VEC3',5126),('COLOR_0','colors','VEC3',5126),('JOINTS_0','joints','VEC4',5123),('WEIGHTS_0','weights','VEC4',5126)]}
        indices=add(m['faces'].ravel(),'SCALAR',5125,34963);gmeshes.append(dict(name=m['name'],primitives=[dict(attributes=attributes,indices=indices,material=len(materials)-1)]));nodes.append(dict(name=m['name'],mesh=len(gmeshes)-1,skin=0))
    times=np.linspace(0,9,109,dtype=np.float32);clock=add(times,'SCALAR',5126,bounds=True);qs=np.stack([pose(t) for t in times]);channels=[];samplers=[]
    for i in range(len(BONES)):
        output=add(qs[:,i,:].copy(),'VEC4',5126);samplers.append(dict(input=clock,output=output,interpolation='LINEAR'));channels.append(dict(sampler=i,target=dict(node=i,path='rotation')))
    g=dict(asset={'version':'2.0','generator':'Skell Motion Sentinel R40'},scene=0,scenes=[{'nodes':[0,*range(len(BONES),len(nodes))]}],nodes=nodes,meshes=gmeshes,materials=materials,skins=[dict(inverseBindMatrices=ibm,joints=list(range(len(BONES))),skeleton=0)],animations=[dict(name='Signal performance',channels=channels,samplers=samplers)],buffers=[{'byteLength':len(binary)}],bufferViews=views,accessors=acc)
    j=json.dumps(g,separators=(',',':')).encode();j+=b' '*((-len(j))%4);b=bytes(binary);Path(path).write_bytes(struct.pack('<4sII',b'glTF',2,12+8+len(j)+8+len(b))+struct.pack('<I4s',len(j),b'JSON')+j+struct.pack('<I4s',len(b),b'BIN\0')+b)
    return g
