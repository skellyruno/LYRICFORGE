#version 330 core
out vec4 outColor;
uniform vec2 uRes;
uniform vec3 uEye,uTarget,uLight;
uniform float uFov,uPower,uAmbient;
uniform int uCount;
uniform vec4 uPos[8],uMat[8],uShape[8];
const float PI=3.14159265;
vec3 rotateY(vec3 v,float a){float c=cos(a),s=sin(a);return vec3(c*v.x+s*v.z,v.y,-s*v.x+c*v.z);}
float hitSphere(vec3 p,vec3 d,float r){float b=dot(p,d),h=b*b-dot(p,p)+r*r;if(h<0.)return 1e5;float t=-b-sqrt(h);if(t<=.001)t=-b+sqrt(h);return t>.001?t:1e5;}
float hitBox(vec3 p,vec3 d,float r){vec3 s=step(vec3(0.),d)*2.-1.;vec3 inv=1./(s*max(abs(d),vec3(.00001)));vec3 a=(-vec3(r)-p)*inv,b=(vec3(r)-p)*inv;vec3 lo=min(a,b),hi=max(a,b);float t=max(max(lo.x,lo.y),lo.z),f=min(min(hi.x,hi.y),hi.z);if(t<=.001)t=f;return f>=t&&t>.001?t:1e5;}
float hit(vec3 p,vec3 d,out int id){float best=1e5;id=-1;if(d.y<-.00001){float f=-p.y/d.y;if(f>.001){best=f;id=8;}}for(int i=0;i<8;i++){if(i>=uCount)break;vec3 q=rotateY(p-uPos[i].xyz,-uShape[i].y),v=rotateY(d,-uShape[i].y);float t=uShape[i].x<.5?hitSphere(q,v,uPos[i].w):hitBox(q,v,uPos[i].w);if(t<best){best=t;id=i;}}return best;}
vec3 normalAt(vec3 p,int i){if(i==8)return vec3(0,1,0);vec3 q=rotateY(p-uPos[i].xyz,-uShape[i].y),n;if(uShape[i].x<.5)n=normalize(q);else{vec3 a=abs(q);n=a.x>=a.y&&a.x>=a.z?vec3(sign(q.x),0,0):a.y>=a.z?vec3(0,sign(q.y),0):vec3(0,0,sign(q.z));}return rotateY(n,uShape[i].y);}
vec3 env(vec3 d){float h=max(d.y,0.);vec3 c=mix(vec3(.028,.036,.043),vec3(.28,.35,.44),pow(h,.65));c+=vec3(1.,.76,.49)*pow(max(dot(d,normalize(vec3(-.5,.7,.3))),0.),28.)*1.25;c+=vec3(.36,.55,.82)*pow(max(dot(d,normalize(vec3(.8,.4,-.5))),0.),12.)*.8;return c;}
vec3 shade(vec3 p,vec3 n,vec3 v,int i){
 vec3 base=vec3(.07,.075,.078);float m=.04,r=.65;
 if(i!=8){base=uMat[i].rgb;m=uMat[i].a;r=uShape[i].z;}
 vec3 l=uLight,h=normalize(l+v);float nv=max(dot(n,v),.001),nl=max(dot(n,l),0.),nh=max(dot(n,h),0.),vh=max(dot(v,h),0.);
 float a=r*r,a2=a*a,den=nh*nh*(a2-1.)+1.;
 float D=a2/(PI*den*den),k=(r+1.)*(r+1.)/8.;
 float G=nv/(nv*(1.-k)+k)*nl/(nl*(1.-k)+k);
 vec3 f0=mix(vec3(.04),base,m),F=f0+(1.-f0)*pow(1.-vh,5.);
 int blocker;float st=hit(p+n*.003,l,blocker);float vis=st<1e4?.08:1.;
 vec3 diffuse=(1.-F)*(1.-m)*base/PI;
 vec3 direct=(diffuse+D*G*F/max(.004,4.*nv*nl))*nl*uPower*vis*vec3(1.,.88,.73);
 vec3 refl=reflect(-v,n),sky=mix(env(refl),vec3(.20,.24,.29),r*r);
 vec3 fres=f0+(1.-f0)*pow(1.-nv,5.);
 vec3 ambient=(base*(1.-m)*env(n)*.7+sky*fres)*uAmbient;
 if(i==8){float fall=exp(-.13*dot(p.xz,p.xz));ambient*=fall;direct*=fall;}
 return direct+ambient;
}
void main(){vec2 uv=(2.*gl_FragCoord.xy-uRes)/uRes.y;vec3 f=normalize(uTarget-uEye),right=normalize(cross(f,vec3(0,1,0))),up=cross(right,f);
 vec3 d=normalize(f+tan(uFov*.5)*(uv.x*right+uv.y*up));int id;float t=hit(uEye,d,id);vec3 col;
 if(id<0)col=env(d)*.32;else{vec3 p=uEye+d*t,n=normalAt(p,id);col=shade(p,n,-d,id);}
 col=col*(2.51*col+.03)/(col*(2.43*col+.59)+.14);col=pow(clamp(col,0.,1.),vec3(1./2.2));outColor=vec4(col,1.);
}