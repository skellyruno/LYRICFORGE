/* R17: bounded editable primitive scene stage. No remote assets or project mutations. */
(()=>{
'use strict';
const $=id=>document.getElementById(id);
const MAX=8, clone=x=>JSON.parse(JSON.stringify(x));
const clamp=(v,a,b)=>Math.min(b,Math.max(a,v));
const seed=()=>({version:1,duration:6,camera:{yaw:24,pitch:17,distance:6.8,fov:42,orbit:45,tx:0,ty:1,tz:0},light:{azimuth:35,elevation:52,power:4,ambient:.8},objects:[
 {name:'Bronze sphere',shape:'sphere',x:-1.05,y:.82,z:0,size:.82,rotation:0,spin:0,color:'#b58a50',metal:.88,rough:.25},
 {name:'Steel block',shape:'box',x:1.05,y:.75,z:0,size:.75,rotation:25,spin:90,color:'#748896',metal:.76,rough:.32}
]});
const cryptPreset=()=>({"version":1,"duration":9,"camera":{"yaw":-28,"pitch":18,"distance":9.4,"fov":41,"orbit":72,"tx":0,"ty":1.3,"tz":0},"light":{"azimuth":42,"elevation":48,"power":7,"ambient":0.65},"objects":[{"name":"Signal core","shape":"sphere","x":0,"y":1.55,"z":0,"size":0.85,"rotation":0,"spin":0,"color":"#36ff17","metal":0.74,"rough":0.17},{"name":"Obsidian plinth","shape":"box","x":0,"y":0.36,"z":0,"size":0.66,"rotation":45,"spin":0,"color":"#14181a","metal":0.88,"rough":0.28},{"name":"Left monolith","shape":"box","x":-1.7,"y":0.8,"z":0.2,"size":0.78,"rotation":35,"spin":105,"color":"#353b3c","metal":0.82,"rough":0.29},{"name":"Right monolith","shape":"box","x":1.7,"y":0.8,"z":0.2,"size":0.78,"rotation":-35,"spin":-105,"color":"#353b3c","metal":0.82,"rough":0.29},{"name":"Left witness","shape":"sphere","x":-1.7,"y":1.86,"z":0.2,"size":0.22,"rotation":0,"spin":0,"color":"#d9e3db","metal":0.82,"rough":0.18},{"name":"Right witness","shape":"sphere","x":1.7,"y":1.86,"z":0.2,"size":0.22,"rotation":0,"spin":0,"color":"#d9e3db","metal":0.82,"rough":0.18},{"name":"Rear sentinel -1","shape":"box","x":-1.3,"y":0.7,"z":-1.8,"size":0.7,"rotation":45,"spin":-45,"color":"#2b3433","metal":0.88,"rough":0.26},{"name":"Rear sentinel 1","shape":"box","x":1.3,"y":0.7,"z":-1.8,"size":0.7,"rotation":45,"spin":45,"color":"#2b3433","metal":0.88,"rough":0.26}]});
const num=(v,a,b)=>typeof v==='number'&&Number.isFinite(v)&&v>=a&&v<=b;
const ranges={x:[-5,5],y:[.05,5],z:[-5,5],size:[.1,2],rotation:[-360,360],spin:[-360,360],metal:[0,1],rough:[.08,1]};
function validate(s){
 const exact=(o,keys)=>o&&typeof o==='object'&&!Array.isArray(o)&&Object.keys(o).sort().join('|')===keys.slice().sort().join('|');
 const fields=(o,r)=>exact(o,Object.keys(r))&&Object.entries(r).every(([k,[a,b]])=>num(o[k],a,b));
 if(!exact(s,['version','duration','camera','light','objects'])||s.version!==1||!num(s.duration,1,20)||
 !fields(s.camera,{yaw:[-180,180],pitch:[-5,80],distance:[2,16],fov:[25,75],orbit:[-360,360],tx:[-5,5],ty:[0,5],tz:[-5,5]})||
 !fields(s.light,{azimuth:[-180,180],elevation:[10,85],power:[0,12],ambient:[0,2]})||
 !Array.isArray(s.objects)||s.objects.length<1||s.objects.length>MAX)throw Error('Invalid stage settings');
 for(const o of s.objects)if(!exact(o,['name','shape','color',...Object.keys(ranges)])||typeof o.name!=='string'||!o.name.trim()||o.name.length>32||
 !['sphere','box'].includes(o.shape)||typeof o.color!=='string'||!/^#[0-9a-f]{6}$/i.test(o.color)||!Object.entries(ranges).every(([k,[a,b]])=>num(o[k],a,b)))throw Error('Invalid object settings');
 return clone(s);
}
const vertex="#version 300 es\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0.,1.);}";
const fragment="#version 300 es\nprecision highp float;\nout vec4 outColor;\nuniform vec2 uRes;\nuniform vec3 uEye,uTarget,uLight;\nuniform float uFov,uPower,uAmbient;\nuniform int uCount;\nuniform vec4 uPos[8],uMat[8],uShape[8];\nconst float PI=3.14159265;\nvec3 rotateY(vec3 v,float a){float c=cos(a),s=sin(a);return vec3(c*v.x+s*v.z,v.y,-s*v.x+c*v.z);}\nfloat hitSphere(vec3 p,vec3 d,float r){float b=dot(p,d),h=b*b-dot(p,p)+r*r;if(h<0.)return 1e5;float t=-b-sqrt(h);if(t<=.001)t=-b+sqrt(h);return t>.001?t:1e5;}\nfloat hitBox(vec3 p,vec3 d,float r){vec3 s=step(vec3(0.),d)*2.-1.;vec3 inv=1./(s*max(abs(d),vec3(.00001)));vec3 a=(-vec3(r)-p)*inv,b=(vec3(r)-p)*inv;vec3 lo=min(a,b),hi=max(a,b);float t=max(max(lo.x,lo.y),lo.z),f=min(min(hi.x,hi.y),hi.z);if(t<=.001)t=f;return f>=t&&t>.001?t:1e5;}\nfloat hit(vec3 p,vec3 d,out int id){float best=1e5;id=-1;if(d.y<-.00001){float f=-p.y/d.y;if(f>.001){best=f;id=8;}}for(int i=0;i<8;i++){if(i>=uCount)break;vec3 q=rotateY(p-uPos[i].xyz,-uShape[i].y),v=rotateY(d,-uShape[i].y);float t=uShape[i].x<.5?hitSphere(q,v,uPos[i].w):hitBox(q,v,uPos[i].w);if(t<best){best=t;id=i;}}return best;}\nvec3 normalAt(vec3 p,int i){if(i==8)return vec3(0,1,0);vec3 q=rotateY(p-uPos[i].xyz,-uShape[i].y),n;if(uShape[i].x<.5)n=normalize(q);else{vec3 a=abs(q);n=a.x>=a.y&&a.x>=a.z?vec3(sign(q.x),0,0):a.y>=a.z?vec3(0,sign(q.y),0):vec3(0,0,sign(q.z));}return rotateY(n,uShape[i].y);}\nvec3 env(vec3 d){float h=max(d.y,0.);vec3 c=mix(vec3(.028,.036,.043),vec3(.28,.35,.44),pow(h,.65));c+=vec3(1.,.76,.49)*pow(max(dot(d,normalize(vec3(-.5,.7,.3))),0.),28.)*1.25;c+=vec3(.36,.55,.82)*pow(max(dot(d,normalize(vec3(.8,.4,-.5))),0.),12.)*.8;return c;}\nvec3 shade(vec3 p,vec3 n,vec3 v,int i){\n vec3 base=vec3(.07,.075,.078);float m=.04,r=.65;\n if(i!=8){base=uMat[i].rgb;m=uMat[i].a;r=uShape[i].z;}\n vec3 l=uLight,h=normalize(l+v);float nv=max(dot(n,v),.001),nl=max(dot(n,l),0.),nh=max(dot(n,h),0.),vh=max(dot(v,h),0.);\n float a=r*r,a2=a*a,den=nh*nh*(a2-1.)+1.;\n float D=a2/(PI*den*den),k=(r+1.)*(r+1.)/8.;\n float G=nv/(nv*(1.-k)+k)*nl/(nl*(1.-k)+k);\n vec3 f0=mix(vec3(.04),base,m),F=f0+(1.-f0)*pow(1.-vh,5.);\n int blocker;float st=hit(p+n*.003,l,blocker);float vis=st<1e4?.08:1.;\n vec3 diffuse=(1.-F)*(1.-m)*base/PI;\n vec3 direct=(diffuse+D*G*F/max(.004,4.*nv*nl))*nl*uPower*vis*vec3(1.,.88,.73);\n vec3 refl=reflect(-v,n),sky=mix(env(refl),vec3(.20,.24,.29),r*r);\n vec3 fres=f0+(1.-f0)*pow(1.-nv,5.);\n vec3 ambient=(base*(1.-m)*env(n)*.7+sky*fres)*uAmbient;\n if(i==8){float fall=exp(-.13*dot(p.xz,p.xz));ambient*=fall;direct*=fall;}\n return direct+ambient;\n}\nvoid main(){vec2 uv=(2.*gl_FragCoord.xy-uRes)/uRes.y;vec3 f=normalize(uTarget-uEye),right=normalize(cross(f,vec3(0,1,0))),up=cross(right,f);\n vec3 d=normalize(f+tan(uFov*.5)*(uv.x*right+uv.y*up));int id;float t=hit(uEye,d,id);vec3 col;\n if(id<0)col=env(d)*.32;else{vec3 p=uEye+d*t,n=normalAt(p,id);col=shade(p,n,-d,id);}\n col=col*(2.51*col+.03)/(col*(2.43*col+.59)+.14);col=pow(clamp(col,0.,1.),vec3(1./2.2));outColor=vec4(col,1.);\n}";

function makeGL(canvas){
 const gl=canvas.getContext('webgl2',{alpha:false,antialias:false,preserveDrawingBuffer:true});
 if(!gl)throw Error('WebGL2 unavailable on this device');
 const compile=(type,src)=>{const sh=gl.createShader(type);gl.shaderSource(sh,src);gl.compileShader(sh);if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS)){const msg=gl.getShaderInfoLog(sh);gl.deleteShader(sh);throw Error(msg);}return sh;};
 const vs=compile(gl.VERTEX_SHADER,vertex),fs=compile(gl.FRAGMENT_SHADER,fragment),program=gl.createProgram();
 gl.attachShader(program,vs);gl.attachShader(program,fs);gl.linkProgram(program);gl.deleteShader(vs);gl.deleteShader(fs);
 if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
 gl.useProgram(program);gl.bindVertexArray(gl.createVertexArray());
 const u=Object.fromEntries(['uRes','uEye','uTarget','uLight','uFov','uPower','uAmbient','uCount','uPos[0]','uMat[0]','uShape[0]'].map(n=>[n,gl.getUniformLocation(program,n)]));
 const rad=x=>x*Math.PI/180,lin=x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4;
 return (scene,time)=>{
  const p=new Float32Array(32),m=new Float32Array(32),s=new Float32Array(32),ratio=time/scene.duration;
  scene.objects.forEach((o,i)=>{p.set([o.x,o.y,o.z,o.size],i*4);const col=[1,3,5].map(n=>lin(parseInt(o.color.slice(n,n+2),16)/255));m.set([...col,o.metal],i*4);s.set([o.shape==='box'?1:0,rad(o.rotation+o.spin*ratio),o.rough,0],i*4);});
  const c=scene.camera,l=scene.light,y=rad(c.yaw+c.orbit*ratio),pitch=rad(c.pitch),az=rad(l.azimuth),el=rad(l.elevation);
  gl.viewport(0,0,canvas.width,canvas.height);gl.uniform2f(u.uRes,canvas.width,canvas.height);
  gl.uniform3f(u.uEye,c.tx+c.distance*Math.sin(y)*Math.cos(pitch),c.ty+c.distance*Math.sin(pitch),c.tz+c.distance*Math.cos(y)*Math.cos(pitch));gl.uniform3f(u.uTarget,c.tx,c.ty,c.tz);
  gl.uniform3f(u.uLight,Math.sin(az)*Math.cos(el),Math.sin(el),Math.cos(az)*Math.cos(el));gl.uniform1f(u.uFov,rad(c.fov));gl.uniform1f(u.uPower,l.power);gl.uniform1f(u.uAmbient,l.ambient);
  gl.uniform1i(u.uCount,scene.objects.length);gl.uniform4fv(u['uPos[0]'],p);gl.uniform4fv(u['uMat[0]'],m);gl.uniform4fv(u['uShape[0]'],s);gl.drawArrays(gl.TRIANGLES,0,3);
 };
}
const root=$('cineStage');if(!root)return;
let scene=seed(),selected=0,render=null,playing=false,clock=0,last=0,raf=0,dirty=true,drag=null,inView=true;
let host=null,project=null,nativeBusy=false,available=false,generation=0;
const canvas=$('stageCanvas'),status=t=>$('stageStatus').textContent=t;
const obj=$('stageObjects');
const objectFields={stageX:'x',stageY:'y',stageZ:'z',stageSize:'size',stageRotation:'rotation',stageSpin:'spin',stageMetal:'metal',stageRough:'rough',stageColor:'color',stageShape:'shape',stageName:'name'};
const globalFields={stageYaw:['camera','yaw'],stagePitch:['camera','pitch'],stageDistance:['camera','distance'],stageFov:['camera','fov'],stageOrbit:['camera','orbit'],stageTargetX:['camera','tx'],stageTargetY:['camera','ty'],stageTargetZ:['camera','tz'],stageAzimuth:['light','azimuth'],stageElevation:['light','elevation'],stagePower:['light','power'],stageAmbient:['light','ambient']};
function resetTake(){const v=$('stageTakeVideo');v.pause();v.removeAttribute('src');v.load();v.hidden=true;}
function syncHost(){const c=host?.context(),valid=!!c&&!c.error&&!c.busy&&!nativeBusy;if(c&&project!==c.id){project=c.id;resetDraft();}const assets=(c?.assets||[]).filter(a=>a.scene_settings?.schema===3);const list=$('stageTakes'),old=list.value;list.replaceChildren(...assets.map(a=>new Option((a.scene_direction?'Directed · ':'Stage · ')+a.duration.toFixed(2)+'s · '+a.id.slice(-6),a.id)));if(!assets.length){const empty=new Option('No rendered stage takes','');empty.disabled=true;list.append(empty);}if(assets.some(a=>a.id===old))list.value=old;list.disabled=!valid||!assets.length;$('stageRender').disabled=!valid||!available;$('stageLoadTake').disabled=!valid||!list.value;$('stagePlace').disabled=!valid||!list.value;const music=$('stageMusic'),chosen=music.value;
const layers=(c?.layers||[]).filter(x=>['music','stem'].includes(x.kind)&&x.gain>0);
music.replaceChildren(new Option('None — ordinary stage',''),...layers.map(x=>new Option(x.asset+' · '+(x.at/30).toFixed(2)+'s',x.id)));
if(layers.some(x=>x.id===chosen))music.value=chosen;
music.disabled=!valid||!layers.length;
$('stageMusicHint').textContent=layers.length?'Timeline start sets the soundtrack range and cutaway position. Music direction appears in the rendered take, not the live draft.':'Add a non-muted music or stem layer to enable direction.';
$('stageRender').textContent=music.value?'Render music-directed take':'Render native take';
$('stageCrypt').disabled=nativeBusy;
$('stageOutput').disabled=nativeBusy;$('stageFps').disabled=nativeBusy;$('stageAt').disabled=nativeBusy;$('stageNativeHint').textContent=available?'Native stage renderer configured':'Install R18 or newer native renderer to export stage footage';}
function resetDraft(){$('stageMusic').value='';++generation;pause();scene=seed();selected=0;clock=0;resetTake();$('stageJob').textContent='';$('stageJson').value='';sync();update();}
function sync(){obj.replaceChildren(...scene.objects.map((o,i)=>new Option(o.name,i)));obj.value=selected;for(const [id,key] of Object.entries(objectFields))$(id).value=scene.objects[selected][key];for(const [id,[group,key]] of Object.entries(globalFields))$(id).value=scene[group][key];$('stageDuration').value=scene.duration;$('stageTime').max=scene.duration;$('stageTime').value=clock;$('stageRemove').disabled=scene.objects.length===1;$('stageAdd').disabled=scene.objects.length>=MAX;$('stageCount').textContent=scene.objects.length+' / '+MAX+' objects';if(nativeBusy){for(const id of [...Object.keys(objectFields),...Object.keys(globalFields),'stageDuration','stageObjects','stageAdd','stageRemove','stageImport','stageReset','stageFrameAll','stageChoreo'])$(id).disabled=true;}else{for(const id of [...Object.keys(objectFields),...Object.keys(globalFields),'stageDuration','stageObjects','stageImport','stageReset','stageFrameAll','stageChoreo'])$(id).disabled=false;}}
function pause(){playing=false;$('stagePlay').textContent='Play';last=0;cancelAnimationFrame(raf);raf=0;}
function visible(){return root.open&&!document.hidden&&canvas.getClientRects().length>0&&inView;}
function paint(){if(!render||!visible())return;render(scene,clock);dirty=false;$('stageClock').textContent=clock.toFixed(2)+' s / '+scene.duration.toFixed(1)+' s';canvas.dataset.frame=clock.toFixed(4);}
function tick(ts){raf=0;if(!visible()){pause();return;}if(playing){if(!last||ts-last>=1000/24){if(last)clock=(clock+(ts-last)/1000)%scene.duration;last=ts;$('stageTime').value=clock;paint();}raf=requestAnimationFrame(tick);}else if(dirty)paint();}
function update(){dirty=true;if(visible()&&!raf)raf=requestAnimationFrame(tick);}
function setup(){if(render)return;try{render=makeGL(canvas);status('WebGL2 ready · editable draft · no timeline changes');$('stagePlay').disabled=false;}catch(e){pause();status('Preview unavailable: '+e.message);$('stagePlay').disabled=true;}}
function change(id,apply){$(id).addEventListener('change',()=>{if(nativeBusy)return;const draft=clone(scene);try{apply(draft,$(id).value);scene=validate(draft);clock=Math.min(clock,scene.duration);sync();update();}catch(e){status(e.message);sync();}});}
for(const [id,key] of Object.entries(objectFields))change(id,(d,v)=>d.objects[selected][key]=['shape','color','name'].includes(key)?v:Number(v));
for(const [id,[group,key]] of Object.entries(globalFields))change(id,(d,v)=>d[group][key]=Number(v));
change('stageDuration',(d,v)=>{d.duration=Number(v);});
obj.onchange=()=>{selected=Number(obj.value);sync();};
$('stageAdd').onclick=()=>{if(scene.objects.length>=MAX)return;const o=clone(seed().objects[0]);o.name='Object '+(scene.objects.length+1);o.x=0;o.y=1.9;o.z=-.65;o.size=.45;scene.objects.push(o);selected=scene.objects.length-1;sync();update();};
$('stageRemove').onclick=()=>{if(scene.objects.length<=1)return;scene.objects.splice(selected,1);selected=Math.min(selected,scene.objects.length-1);sync();update();};
$('stagePlay').onclick=()=>{if(!render)return;if(playing){pause();return;}playing=true;last=0;$('stagePlay').textContent='Pause';update();};
$('stageTime').oninput=()=>{pause();clock=Number($('stageTime').value);update();};
$('stageQuality').onchange=()=>{const w=Number($('stageQuality').value);canvas.width=w;canvas.height=w*9/16;update();};
$('stageExport').onclick=()=>{$('stageJson').value=JSON.stringify(scene,null,2);status('Draft JSON ready to copy.');};
$('stageImport').onclick=()=>{try{const raw=$('stageJson').value;if(raw.length>16000)throw Error('Draft exceeds size limit');const next=validate(JSON.parse(raw));pause();scene=next;selected=0;clock=0;sync();update();status('Draft imported · timeline unchanged');}catch(e){status('Import rejected: '+e.message);}};
$('stageFrameAll').onclick=()=>{pause();const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];for(const o of scene.objects){const r=o.size*(o.shape==='box'?Math.sqrt(3):1);[o.x,o.y,o.z].forEach((v,i)=>{lo[i]=Math.min(lo[i],v-r);hi[i]=Math.max(hi[i],v+r);});}const center=lo.map((v,i)=>(v+hi[i])/2),radius=Math.hypot(...hi.map((v,i)=>(v-lo[i])/2));const c=scene.camera;c.tx=clamp(center[0],-5,5);c.ty=clamp(center[1],0,5);c.tz=clamp(center[2],-5,5);const required=radius/Math.sin(c.fov*Math.PI/360)*1.05;c.distance=clamp(required,2,16);sync();update();status(required>16?'Framing reached maximum camera distance; widen the field of view.':'Camera framed around all objects.');};
$('stageChoreo').onclick=()=>{pause();scene.camera.orbit=45;scene.camera.pitch=17;scene.duration=6;clock=0;sync();update();status('Reveal orbit applied · object animation preserved');};
$('stageCrypt').onclick=()=>{if(nativeBusy)return;pause();scene=validate(cryptPreset());selected=0;clock=0;sync();update();status('Crypt Overture loaded · original procedural stage');};
$('stageReset').onclick=()=>{pause();scene=seed();selected=0;clock=0;sync();update();status('Default stage restored');};
canvas.addEventListener('pointerdown',e=>{if(e.button!==0||nativeBusy)return;pause();drag={x:e.clientX,y:e.clientY,yaw:scene.camera.yaw,pitch:scene.camera.pitch};canvas.setPointerCapture(e.pointerId);});
canvas.addEventListener('pointermove',e=>{if(!drag)return;scene.camera.yaw=clamp(drag.yaw+(e.clientX-drag.x)*.4,-180,180);scene.camera.pitch=clamp(drag.pitch-(e.clientY-drag.y)*.3,-5,80);$('stageYaw').value=scene.camera.yaw;$('stagePitch').value=scene.camera.pitch;update();});
for(const event of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(event,()=>drag=null);
canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();pause();render=null;status('Graphics context lost. Waiting for restoration.');});
canvas.addEventListener('webglcontextrestored',()=>{setup();$('stagePlay').disabled=!render;update();});
root.addEventListener('toggle',()=>{if(root.open){setup();update();}else pause();});
document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();else update();});
new IntersectionObserver(entries=>{inView=entries[0].isIntersecting;if(!inView)pause();else update();}).observe(canvas);
const take=()=>host?.context()?.assets.find(a=>a.id===$('stageTakes').value&&a.scene_settings?.schema===3);
function showTake(a){const v=$('stageTakeVideo');v.src=host.url('cinematic-media/'+a.id);v.hidden=false;$('stageTakePanel').open=true;}
$('stageLoadTake').onclick=()=>{const a=take();if(!a||nativeBusy)return;try{pause();scene=validate(a.scene_settings.stage);selected=0;clock=0;$('stageFps').value=a.scene_settings.fps;if(a.scene_direction){$('stageAt').value=a.scene_direction.at/30;$('stageMusic').value=a.scene_direction.layer;}
else $('stageMusic').value='';
sync();update();showTake(a);$('stageJob').textContent=a.scene_direction?'Editable copy loaded; directed footage is immutable. Re-render to change it.':'Editable copy loaded; original take unchanged.';}catch(e){$('stageJob').textContent=e.message;}};
$('stageMusic').onchange=()=>{$('stageRender').textContent=$('stageMusic').value?'Render music-directed take':'Render native take';};
$('stageTakes').onchange=()=>{const a=take();if(a?.scene_direction)$('stageAt').value=a.scene_direction.at/30;syncHost();};
$('stagePlace').onclick=()=>{const a=take();if(!a||nativeBusy)return;try{if(a.scene_direction){const d=a.scene_direction,l=host.context().layers.find(x=>x.id===d.layer);
if(Math.round(Number($('stageAt').value)*30)!==d.at||!l||l.asset!==d.asset||l.gain<=0||d.at<l.at||d.at+Math.floor(a.duration*30+1e-7)>l.at+l.length||l.offset+d.at-l.at!==d.offset)throw Error('Soundtrack timing changed; render a new directed take at the current position.');}
host.prepare(a,Number($('stageAt').value));$('stageJob').textContent='Cutaway prepared. Review and click Add layer.';}catch(e){$('stageJob').textContent=e.message;}};
$('stageRender').onclick=async()=>{const ctx=host?.context();if(!ctx||ctx.busy||nativeBusy||!available)return;pause();const token=generation,snapshot=clone(scene),fps=Number($('stageFps').value),format=$('stageOutput').value,frames=Math.round(snapshot.duration*fps),music=$('stageMusic').value,at=Math.round(Number($('stageAt').value)*30);nativeBusy=true;host.setBusy(true);sync();syncHost();try{const r=await host.post(music?'scene-direct':'scene-render',{revision:ctx.revision,scene:{schema:3,template:'stage',frames,fps,stage:snapshot},format,...(music?{music_layer:music,at}:{})});const job=await host.job(r.job_id,j=>{if(token===generation&&host.context()?.id===ctx.id)host.showJob($('stageJob'),j);});if(token!==generation||host.context()?.id!==ctx.id)return;await host.reload();const c=host.context();if(token!==generation||c?.id!==ctx.id||c.revision!==ctx.revision)return;syncHost();const a=c.assets.find(a=>a.id===job.outputs.asset_id);if(!a)throw Error('Take rendered; reload sequence to locate asset.');$('stageTakes').value=a.id;showTake(a);$('stageJob').textContent='Registered '+a.id+' · '+a.duration.toFixed(2)+'s'+(a.scene_direction?' · Music-directed, silent cutaway':'');}catch(e){if(token===generation)$('stageJob').textContent=e.message||String(e);}finally{nativeBusy=false;host.setBusy(false);sync();syncHost();}};
window.attachSkellStage=h=>{host=h;syncHost();return {sync:syncHost,reset:()=>{project=null;available=false;resetDraft();syncHost();},setAvailable:v=>{available=!!v;syncHost();}};};
sync();
})();