#version 330 core
out vec4 outColor;
uniform vec2 uRes;
uniform vec3 uEye,uTarget,uLight;
uniform float uFov,uPower,uAmbient;
uniform int uCount;
uniform vec4 uPos[8],uMat[8],uShape[8];
vec3 ry(vec3 p,float a){float c=cos(a),s=sin(a);return vec3(c*p.x+s*p.z,p.y,-s*p.x+c*p.z);}
float ell(vec3 p,vec3 r){return (length(p/r)-1.)*min(r.x,min(r.y,r.z));}
float box(vec3 p,vec3 r){vec3 d=abs(p)-r;return length(max(d,0.))+min(max(d.x,max(d.y,d.z)),0.);}
vec2 nearHit(vec2 a,vec2 b){return a.x<b.x?a:b;}
float ring(vec3 p,float r,float w){return length(vec2(length(p.xy)-r,p.z))-w;}
float hash(vec3 p){return fract(sin(dot(p,vec3(127.1,311.7,74.7)))*43758.5453);}
// A single, fixed sculpt: all shots share these proportions and materials.
vec2 figure(vec3 p){
 vec3 q=ry(p-uPos[0].xyz,-uShape[0].y)/uPos[0].w;
 vec3 a=vec3(abs(q.x),q.y,q.z);
 float hood=ell(q-vec3(0,.04,-.09),vec3(.59,.74,.54));
 hood=max(hood,-ell(q-vec3(0,-.02,.32),vec3(.43,.57,.48)));
 float torso=ell(q-vec3(0,-.98,-.08),vec3(.96,.91,.43));
 float hem=max(abs(q.x)-(.57+.15*clamp(-q.y,0.,2.)),abs(q.z+.11)-.38);
 hem=max(hem,max(q.y+.87,-2.02-q.y));
 float fold=.004*sin(13.*q.x+2.*q.y)+.002*sin(29.*q.x-5.*q.y);
 vec2 d=vec2(min(hood,min(torso,hem))+fold,1.);
 float skull=min(ell(q-vec3(0,.12,.04),vec3(.365,.455,.33)),ell(q-vec3(0,-.24,.13),vec3(.26,.25,.255)));
 skull=min(skull,ell(a-vec3(.205,-.13,.14),vec3(.12,.065,.10)));
 float eye=ell(a-vec3(.151,.065,.33),vec3(.136,.118,.20));
 float nose=ell(vec3(q.x*(1.3+clamp(q.y+.10,-.1,.1)*4.),q.y+.10,q.z-.353),vec3(.078,.12,.19));
 float mouth=ell(q-vec3(0,-.296,.33),vec3(.212,.064,.14));
 float cut=-min(eye,min(nose,mouth));
 d=nearHit(d,vec2(max(skull,cut),cut>skull?8.:2.));
 // Individual teeth separated by narrow seams; set behind the lip of the mask.
 float tx=mod(q.x+.225,.05)-.025;
 float tooth=box(vec3(tx,q.y+.295,q.z-.288),vec3(.020,.024,.032));
 tooth=max(tooth,abs(q.x)-.218);d=nearHit(d,vec2(tooth,2.));
 float brow=ell(a-vec3(.15,.16,.24),vec3(.13,.033,.09));d=nearHit(d,vec2(brow,2.));
 float pupil=ell(a-vec3(.151,.063,.15),vec3(.027,.024,.030));d=nearHit(d,vec2(pupil,3.));
 float seam=ring(vec3(q.x,q.y+.08,q.z+.05),.52,.007);seam=max(seam,q.y+.49);d=nearHit(d,vec2(seam,4.));
 return vec2(d.x*uPos[0].w,d.y);
}
vec2 scene(vec3 p){
 vec2 d=vec2(p.y,5.);
 d=nearHit(d,figure(p));
 // Art-directed moving signal and engraved concentric halo.
 if(uCount>1){vec3 q=p-uPos[1].xyz;float s=length(q)-uPos[1].w;d=nearHit(d,vec2(s,6.));
 float r=ring(ry(q,uShape[1].y),uPos[1].w*1.55,.012);d=nearHit(d,vec2(r,4.));}
 vec3 h=p-vec3(0,2.02,-.85);d=nearHit(d,vec2(ring(h,1.16,.024),4.));d=nearHit(d,vec2(ring(h,1.27,.012),4.));
 for(int i=2;i<8;i++){if(i>=uCount)break;vec3 q=ry(p-uPos[i].xyz,-uShape[i].y);float s=box(q,vec3(uPos[i].w,2.2,uPos[i].w*.72))-.025;d=nearHit(d,vec2(s,7.+float(i)));}
 return d;
}
vec3 normalAt(vec3 p){vec2 e=vec2(.0025,0);return normalize(vec3(scene(p+e.xyy).x-scene(p-e.xyy).x,scene(p+e.yxy).x-scene(p-e.yxy).x,scene(p+e.yyx).x-scene(p-e.yyx).x));}
void main(){
 vec2 uv=(2.*gl_FragCoord.xy-uRes)/uRes.y;vec3 fw=normalize(uTarget-uEye),rt=normalize(cross(fw,vec3(0,1,0))),up=cross(rt,fw);vec3 rd=normalize(fw+tan(uFov*.5)*(uv.x*rt+uv.y*up));
 float t=.05;vec2 hit=vec2(1.,0.);for(int i=0;i<92;i++){hit=scene(uEye+rd*t);if(hit.x<.003||t>20.)break;t+=max(.006,hit.x*.91);}
 vec3 accent=max(uMat[1].rgb,vec3(.03));vec3 fog=vec3(.004,.008,.013);vec3 col=fog*(1.+.45*max(rd.y,0.));
 if(t<20.&&hit.x<.004){vec3 p=uEye+rd*t,n=normalAt(p),v=-rd,l=normalize(uLight);float id=hit.y;vec3 base=vec3(.021,.028,.038);float rough=.5;
 if(id==1.){base=uMat[0].rgb*(.65+.35*hash(floor(p*180.)));rough=.72;}
 if(id==2.){base=vec3(.26,.29,.30)*(.80+.20*hash(floor(p*230.)));rough=.38;}
 if(id==4.){base=vec3(.19,.14,.085);rough=.20;}
 if(id==8.){base=vec3(.009,.011,.014);rough=.91;}
 if(id==5.){float seam=smoothstep(.465,.49,max(abs(fract(p.x*.8)-.5),abs(fract(p.z*.8)-.5)));base=vec3(.018,.022,.025)*(1.-.38*seam);rough=.72;}
 if(id>=9.){int k=int(id)-7;base=uMat[k].rgb*(.8+.2*cos(p.y*42.));rough=max(.2,uShape[k].z);}
 float nl=max(dot(n,l),0.);vec3 rim=normalize(vec3(.72,.43,-.53));float nr=max(dot(n,rim),0.);float nv=max(dot(n,v),0.);float spec=pow(max(dot(n,normalize(l+v)),0.),mix(90.,8.,rough));
 float ao=clamp(scene(p+n*.075).x/.075,.16,1.);vec3 toOrb=uPos[1].xyz-p;float dist=length(toOrb);float bounce=max(dot(n,toOrb/max(.001,dist)),0.)/(.30+dist*dist);
 col=base*(.08+.45*uAmbient)*ao+base*nl*uPower*.27*vec3(.94,.83,.70)+base*nr*1.5*vec3(.25,.54,.82)+spec*(id==1.?.008:id==8.?.002:.10)*uPower*vec3(.85,.93,1.)+pow(1.-nv,3.)*(id==1.?.025:id==8.?.005:.065)*vec3(.35,.65,.76)+accent*bounce*(id==8.?.012:.095);
 if(id==3.)col=accent*(.06+.09*uPower);
 if(id==6.){float veins=.7+.3*cos(17.*atan(n.y,n.x)+9.*n.z+uShape[1].y*3.);col=accent*(.65+veins*1.2)+pow(1.-nv,3.)*.8;}
 col=mix(col,fog,1.-exp(-.025*t));}
 float along=dot(uPos[1].xyz-uEye,rd);float beam=length(uEye+rd*max(0.,along)-uPos[1].xyz);if(along>0.&&along<t+.2)col+=accent*.07*exp(-beam*beam*3.5);
 col+=vec3(.006,.015,.024)*exp(-pow(uv.x+.4*uv.y,2.)*8.)*(.65+.35*sin(uv.y*7.+uShape[1].y));
 col*=exp(-.20*dot(uv,uv));col=col*(2.51*col+.03)/(col*(2.43*col+.59)+.14);col=pow(clamp(col,0.,1.),vec3(1./2.2));outColor=vec4(col,1.);
}
