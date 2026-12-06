/* SkellyMotion autonomous tools: Autopilot, song Shorts and the long-video Clip Studio.
 * Self-contained so the lyric editor (app.js) stays untouched apart from window.SkellyBridge.
 * All user/transcript/AI text is inserted with textContent, never innerHTML. */
(() => {
'use strict';
const $ = (id) => document.getElementById(id);
const bridge = () => window.SkellyBridge || null;
const toast = (message, error = false) => { const b = bridge(); if (b && b.toast) b.toast(message, error); };

async function api(path, options = {}) {
  let mode = 'balanced';
  try { mode = localStorage.getItem('skellymotion-perf-mode') || 'balanced'; } catch { /* storage can be blocked */ }
  const response = await fetch(path, { ...options, headers: { 'X-Perf-Mode': mode, ...(options && options.headers) } });
  if (!response.ok) {
    let reason; try { reason = (await response.json()).detail; } catch (e) { /* not JSON */ }
    throw new Error(typeof reason === 'string' ? reason : 'Request failed (' + response.status + ')');
  }
  return response.json();
}
const send = (method, path, body) => api(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
const post = (path, body) => send('POST', path, body);

function el(tag, props, ...kids) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (key === 'class') node.className = value;
    else if (key === 'text') node.textContent = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (value !== undefined && value !== null && value !== false) node.setAttribute(key, value === true ? '' : value);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined) node.append(kid);
  return node;
}
const clock = (s) => { s = Math.round(Math.max(0, Number(s) || 0)*10)/10; return Math.floor(s / 60) + ':' + (s % 60).toFixed(1).padStart(4, '0'); };
const STAGES = {
  preparing: 'Getting ready', finding_visuals: 'Finding pictures', autopilot_prepare: 'Preparing lyrics', autopilot_full_render: 'Rendering the full video',
  autopilot_shorts: 'Picking and rendering Shorts', encoding: 'Encoding', checking_encoder: 'Checking encoder',
  cpu_fallback: 'Switching to CPU encoder', cached: 'Reusing an identical earlier render', analyzing_video: 'Analyzing video',
  complete: 'Done', error: 'Failed', mv_analyze: 'Finding the beat', mv_footage: 'Scanning your footage', mv_render: 'Cutting to the beat',
  anim_render: 'Rendering the animation', viz_render: 'Rendering the visualizer', viz_lyrics: 'Adding the lyrics', ab_analyze: 'Matching loudness',
  stream_intro: 'Rendering the intro', stream_starting: 'Rendering Starting Soon', stream_brb: 'Rendering Be Right Back', stream_ending: 'Rendering the ending',
  speed_render: 'Changing the speed', trim_render: 'Cutting the video', shrink_render: 'Shrinking the video', sheet_frames: 'Grabbing frames',
  gif_render: 'Making the GIF', enhance_render: 'Cleaning up the audio', lower_render: 'Adding the lower third',
  repurpose_portrait: 'Making the vertical version', repurpose_square: 'Making the square version',
  thumbs_pick: 'Finding the best frame', thumbs_render: 'Designing thumbnails'
};
const stageText = (job) => STAGES[job.stage] || String(job.stage || '').replace(/_/g, ' ').replace(/^short (\d+) of (\d+)$/, 'Short $1 of $2')
  .replace(/^clip (\d+) of (\d+)$/, 'Clip $1 of $2');

async function runJob(jobId, onUpdate) {
  for (let i = 0; i < 7200; i++) {
    const job = await api('/api/jobs/' + encodeURIComponent(jobId));
    onUpdate(job);
    if (job.status === 'done' || job.status === 'error' || job.status==='cancelled'){cancelling.delete(jobId);etaClock.delete(jobId);if(job.status==='done')return job;throw new Error(job.error || (job.status==='cancelled'?'Job cancelled':'The job failed'));}
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error('Timed out waiting for the job');
}
const cancelling = new Set();
/* "about 2 min left", from how fast this job has moved so far. Only shown once there is enough to go on. */
const etaClock = new Map();
function etaText(job) {
  const now = Date.now(), p = job.progress || 0;
  if (!job.id || job.status !== 'rendering') { if (job.id) etaClock.delete(job.id); return ''; }
  if (!etaClock.has(job.id)) etaClock.set(job.id, { t0: now, p0: p });
  const { t0, p0 } = etaClock.get(job.id), seconds = (now - t0) / 1000;
  if (p - p0 < 8 || p >= 97 || seconds < 5) return '';
  const left = Math.round(seconds * (100 - p) / (p - p0));
  return ' · about ' + (left < 90 ? Math.max(5, Math.round(left / 5) * 5) + ' s' : Math.round(left / 60) + ' min') + ' left';
}
function showStatus(node, job) {
  node.classList.remove('hidden');
  node.textContent = stageText(job) + ' · ' + (job.progress || 0) + '%' + etaText(job) + (job.encoder_used ? ' · ' + job.encoder_used : '');
  if (!job.id || job.status !== 'rendering') return;
  const asked = cancelling.has(job.id);
  node.append(' ', el('button', { type: 'button', class: 'tiny-btn cancel-job', text: asked ? 'Cancelling…' : 'Cancel', disabled: asked, onclick: async () => {
    cancelling.add(job.id);
    try { await post('/api/jobs/' + encodeURIComponent(job.id) + '/cancel', {}); } catch (e) { cancelling.delete(job.id); toast(e.message, true); }
  } }));
}
function copyButton(label, getText) {
  return el('button', { type: 'button', class: 'tiny-btn', text: label, onclick: async (e) => {
    try { await navigator.clipboard.writeText(getText()); e.target.textContent = 'Copied'; setTimeout(() => { e.target.textContent = label; }, 1400); }
    catch (err) { toast('Copy failed. Select the text and copy it manually.', true); }
  } });
}

/* ---------- finished-file list, shared by Shorts and clips ---------- */
function renderOutputs(container, items, kind, projectId, full) {
  container.replaceChildren();
  if (full) container.append(el('div', { class: 'auto-result' },
    el('strong', { text: 'Full video' }), el('video', { controls: true, preload: 'metadata', src: full }),
    el('a', { class: 'download-btn', href: full, text: 'Download full video' })));
  for (const item of items) {
    const tags = (item.tags || []).map((t) => '#' + String(t).replace(/\s+/g, '')).join(' ');
    container.append(el('div', { class: 'auto-result' },
      el('strong', { text: kind + ' ' + item.n + ' · ' + clock(item.start) + ' to ' + clock(item.end) }),
      el('video', { controls: true, preload: 'metadata', src: item.url }),
      el('div', { class: 'auto-meta' }, el('b', { text: item.title || item.hook || '' }), el('small', { text: item.description || '' }), el('small', { text: tags })),
      el('div', { class: 'auto-actions' },
        el('a', { class: 'tiny-btn', href: item.url, download: '', text: 'Download' }),
        copyButton('Copy title', () => item.title || ''),
        copyButton('Copy description + tags', () => (item.description || '') + '\n\n' + tags)),
      (item.translations || []).length || (item.translation_errors || []).length ? el('div', { class: 'auto-actions' },
        ...(item.translations || []).map((t) => el('a', { class: 'tiny-btn', href: t.url, download: '', text: t.language })),
        ...(item.translation_errors || []).map((t) => el('small', { class: 'auto-reasons', text: t.lang + ' failed: ' + t.error }))) : null));
  }
  container.append(el('a', { class: 'download-btn', href: '/api/projects/' + projectId + '/bundle.zip', text: 'Download everything (.zip)' }));
}

/* ---------- Song mode: Autopilot + Shorts in the editor ---------- */
const song = { picks: [], busy: false, stop: null };
function projectLines() { const b = bridge(); const s = b && b.state(); return s && s.lines && s.lines.length ? s.lines : undefined; }

async function runAutopilot() {
  const b = bridge(); const id = b && b.state().id;
  if (!id) { toast('Open or upload a song first.', true); return; }
  if (song.busy) return;
  song.busy = true;
  const status = $('autoStatus'); const buttons = [$('autoRunBtn'), $('autopilotFromReview')];
  buttons.forEach((x) => { x.disabled = true; });
  b.panel('auto');
  try {
    const { job_id } = await post('/api/projects/' + id + '/autopilot', {
      preset: $('autoPreset').value, aspect: $('autoAspect').value, shorts: Number($('autoShortCount').value),
      hooks: $('autoHooks').checked, lines: projectLines() });
    const job = await runJob(job_id, (j) => showStatus(status, j));
    const out = job.outputs || {};
    status.textContent = 'Done. ' + (out.shorts ? out.shorts.length + ' Short(s) and ' : '') + 'the full video are ready.' +
      (out.auto_confirmed ? ' Lyrics were accepted without review, so skim them in the editor.' : '');
    renderOutputs($('autoResults'), out.shorts || [], 'Short', id, out.full);
    await b.reloadProject(id);
    b.panel('auto');
  } catch (e) { status.classList.remove('hidden'); status.textContent = 'Autopilot stopped: ' + e.message; toast(e.message, true); }
  finally { song.busy = false; buttons.forEach((x) => { x.disabled = false; }); }
}

// Offline Director: semantic asset matching, transcript cuts, scene cache and final mux.
let directorBusy=false, directorProject=null, directorRecording=null;
const currentDirector=id=>bridge()?.state().id===id;
const numberSetting=(id,fallback)=>{const v=$(id)?.value;return v!==''&&v!=null&&Number.isFinite(Number(v))?Number(v):fallback;};
function compressorDemoSettings(){try{return $('directorCompressorLab')?.contentWindow?.demoSettings?.()||{};}catch{return {};}}
function directorPayload(){const b=bridge();return {output_fps:Number($('directorFps')?.value)||null,visual_theme:$('directorTheme')?.value||null,skell_terminology:$('directorSkellTerms')?.value?$('directorSkellTerms').value==='on':null,title_style:$('directorTitleStyle')?.value||'slide',title_motion:!!$('directorTitleMotion')?.checked,guided_replay:!!$('directorGuidedReplay')?.checked,transition_style:$('directorTransitionStyle')?.value||'dissolve',transition_seconds:numberSetting('directorTransitionSeconds',.32),caption_style:$('directorCaptionStyle')?.value||'karaoke',caption_scale:numberSetting('directorCaptionScale',1),voice_style:$('directorVoiceStyle')?.value||'natural',music_gain:numberSetting('directorMusicGain',1),cue_gain:numberSetting('directorCueGain',1),compressor_demo:compressorDemoSettings(),cinematic_finish:$('directorCinematic').checked,sound_design:$('directorSoundDesign').checked,preset:$('directorPreset').value,brand:$('directorBrand').value,preview:$('directorPreview').checked,music:$('directorMusic').checked,auto_pictures:$('directorAutoPictures').checked,output_format:$('directorFormat').value,start_seconds:Number($('directorStart').value)||0,intensity:$('directorIntensity').value,motion:$('directorMotion').value,transitions:$('directorTransitions').checked,diagrams:$('directorDiagrams').checked,local_ai:$('directorLocalAI').checked,semantic_vision:$('directorSemantic').checked,lines:projectLines(),settings:b.state().settings};}
function directorStatus(message,error=false){const node=$('directorStatus');node.classList.remove('hidden');node.textContent=message;if(error)toast(message,true);}
function directorSceneList(plan){const review=plan.review||{}; $('directorReview').replaceChildren(el('div',{class:'director-scene'},el('b',{text:'Review · '+(review.errors||0)+' errors · '+(review.warnings||0)+' warnings'}),el('small',{text:plan.beat_aligned?'Beat grid · '+plan.bpm+' BPM':'Phrase / timed cuts'}),...(review.issues||[]).slice(0,8).map(i=>el('small',{text:i.message}))));const node=$('directorScenes');node.replaceChildren(...(plan.scenes||[]).map((s,i)=>el('div',{class:'director-scene'},el('span',{text:clock(s.start)+'–'+clock(s.end)}),el('b',{text:(i+1)+'. '+s.type.replace('_',' ')}),el('small',{text:s.asset_name||s.text||''}),s.recorded_demo?el('small',{text:'Actual recording · '+clock(s.asset_start||0)}):s.guided_replay?el('small',{text:'Guided captured-state replay'}):null,s.source?el('small',{text:(s.source.provider==='Local AI'?'AI illustration · ':'Illustrative · ')+s.source.license+' · '+s.source.creator}):null,s.asset&&!s.recorded_demo&&(/\.(png|jpg|jpeg|webp)$/i.test(s.asset))?el('img',{class:'director-thumb',src:'/api/projects/'+bridge().state().id+'/director/assets/'+encodeURIComponent(s.asset),alt:s.asset_name||'Illustrative image',loading:'lazy'}):null)));}
function directorAssetCard(a,id){
 const route='/api/projects/'+id+'/director/assets/'+encodeURIComponent(a.id);let point=[...(a.focus_point||[null,null])];
 const desc=el('input',{type:'text',maxlength:300,value:a.description||'', 'aria-label':'Asset description'});
 const role=el('select',{'aria-label':'Asset role'},...['auto','plugin_recording','plugin_state','broll','document'].map(r=>el('option',{value:r,text:r.replaceAll('_',' '),selected:r===(a.role||'auto')})));
 const group=el('input',{maxlength:64,value:a.group||'',placeholder:'State group','aria-label':'State group'}),order=el('input',{type:'number',min:0,max:999,value:a.order||0,'aria-label':'State number'});
 const start=el('input',{type:'number',min:0,step:.1,value:a.trim_start||0,'aria-label':'Trim start seconds'}),end=el('input',{type:'number',min:0,step:.1,value:a.trim_end||0,'aria-label':'Trim end seconds (0 = end)'});
 const focusText=el('small',{text:point[0]==null?'Focus: auto':'Focus: '+point.map(x=>Number(x).toFixed(2)).join(', ')});
 const thumb=a.kind==='image'?el('img',{class:'director-edit-thumb',src:route,alt:a.name,loading:'lazy',onclick:e=>{const rect=e.target.getBoundingClientRect();if(rect.width&&rect.height){point=[Math.max(0,Math.min(1,(e.clientX-rect.left)/rect.width)),Math.max(0,Math.min(1,(e.clientY-rect.top)/rect.height))];focusText.textContent='Focus: '+point.map(x=>x.toFixed(2)).join(', ');}}}):el('video',{class:'director-proof',src:route,controls:true,preload:'none'});
 const update=async disabled=>{if(directorBusy||!currentDirector(id))return;directorBusy=true;try{await send('PUT',route,{description:desc.value,role:role.value||a.role||'auto',group:group.value,order:Number(order.value)||0,focus_x:point[0],focus_y:point[1],trim_start:Number(start.value)||0,trim_end:Number(end.value)||0,disabled});await refreshDirectorAssets(id);if(currentDirector(id))directorStatus('Visual library updated.');}catch(e){if(currentDirector(id))directorStatus(e.message,true);}finally{directorBusy=false;}};
 return el('details',{class:'director-asset-card'},el('summary',{text:(a.disabled?'Disabled · ':'')+a.name}),thumb,el('small',{text:(a.source?'Illustration · ':'')+a.kind+(a.features?.duration?' · '+clock(a.features.duration):'')}),desc,role,el('div',{class:'director-asset-pair'},group,order),a.kind==='video'?el('div',{class:'director-asset-pair'},start,end):null,a.kind==='image'?el('div',{class:'director-asset-pair'},focusText,el('button',{type:'button',class:'tiny-btn',text:'Auto focus',onclick:()=>{point=[null,null];focusText.textContent='Focus: auto';}})):null,el('div',{class:'director-asset-pair'},el('button',{type:'button',class:'tiny-btn',text:'Save metadata',onclick:()=>update(!!a.disabled)}),el('button',{type:'button',class:'tiny-btn',text:a.disabled?'Restore':'Disable (keep file)',onclick:()=>update(!a.disabled)})));
}
async function refreshDirectorAssets(id){const data=await api('/api/projects/'+id+'/director/assets');if(!currentDirector(id))return;directorProject=id;$('directorAssetsList').replaceChildren(...data.assets.map(a=>directorAssetCard(a,id)));}
async function refreshCurrentDirector(){const id=bridge()?.state().id;if(!id){toast('Open a project first.',true);return;}try{await refreshDirectorAssets(id);}catch(e){directorStatus(e.message,true);}}
async function sendDirectorFile(id,file,role,group,order,description){const form=new FormData();form.append('file',file);form.append('description',description);form.append('role',role);form.append('group',group);form.append('order',String(order));return api('/api/projects/'+id+'/director/assets',{method:'POST',body:form});}
async function uploadDirectorAssets(){const id=bridge()?.state().id;if(!id){toast('Open a song or voiceover first.',true);$('directorAssets').value='';return;}if(directorBusy)return;directorBusy=true;try{const files=Array.from($('directorAssets').files||[]),role=$('directorAssetRole').value||'auto',group=$('directorStateGroup').value||'',order=numberSetting('directorStateOrder',0),description=$('directorAssetDescription').value||'';for(let i=0;i<files.length;i++){if(!currentDirector(id))break;directorStatus('Importing visual '+(i+1)+' / '+files.length);await sendDirectorFile(id,files[i],role,group,Math.min(999,order+i),description);}await refreshDirectorAssets(id);if(currentDirector(id))directorStatus('Assets ready.');}catch(e){if(currentDirector(id))directorStatus(e.message,true);}finally{directorBusy=false;$('directorAssets').value='';}}
async function captureDirector(){
 const id=bridge()?.state().id;if(!id||directorBusy||directorRecording){toast('Open an idle project first.',true);return;}
 if(!navigator.mediaDevices?.getDisplayMedia||typeof MediaRecorder==='undefined'){directorStatus('Screen capture is unavailable here. Import a recording from your DAW or OBS.',true);return;}
 const description=$('directorAssetDescription').value||'Plugin control demonstration';directorBusy=true;let stream;
 try{
  stream=await navigator.mediaDevices.getDisplayMedia({video:{frameRate:{ideal:30,max:30}},audio:false});
  if(!currentDirector(id)){stream.getTracks().forEach(t=>t.stop());directorBusy=false;return;}
  const type=['video/webm;codecs=vp9','video/webm;codecs=vp8','video/webm'].find(t=>MediaRecorder.isTypeSupported(t));
  if(!type)throw new Error('WebM screen recording is unavailable. Import an external recording.');
  const recorder=new MediaRecorder(stream,{mimeType:type,videoBitsPerSecond:2500000});let chunks=[],bytes=0,failed=false,timer;
  const stop=()=>{if(recorder.state!=='inactive')recorder.stop();};
  directorRecording={stop};$('directorCapture').disabled=true;$('directorCaptureStop').classList.remove('hidden');
  recorder.addEventListener('dataavailable',e=>{if(e.data.size){bytes+=e.data.size;if(bytes<=70*1024*1024)chunks.push(e.data);else{failed=true;stop();}}});
  recorder.addEventListener('error',()=>{failed=true;stop();});
  recorder.addEventListener('stop',async()=>{clearTimeout(timer);stream.getTracks().forEach(t=>t.stop());directorRecording=null;$('directorCapture').disabled=false;$('directorCaptureStop').classList.add('hidden');try{if(failed||!chunks.length)throw new Error('Recording was empty or exceeded the size limit.');if(!currentDirector(id)){toast('Recording not imported because the project changed.',true);return;}const file=new File(chunks,'plugin-recording-'+Date.now()+'.webm',{type:'video/webm'});await sendDirectorFile(id,file,'plugin_recording','',0,description);await refreshDirectorAssets(id);if(currentDirector(id))directorStatus('Actual plugin recording imported.');}catch(e){if(currentDirector(id))directorStatus(e.message,true);}finally{directorBusy=false;chunks=[];}});
  stream.getVideoTracks().forEach(t=>t.addEventListener('ended',stop,{once:true}));recorder.start(1000);timer=setTimeout(stop,60000);directorStatus('Recording selected window · stop when finished.');
 }catch(e){stream?.getTracks().forEach(t=>t.stop());directorRecording=null;directorBusy=false;$('directorCapture').disabled=false;$('directorCaptureStop').classList.add('hidden');if(currentDirector(id))directorStatus('Capture unavailable: '+e.message,true);}
}
async function runDirector(render){const id=bridge()?.state().id;if(!id){toast('Open a song or voiceover first.',true);return;}if(directorBusy||song.busy)return;const payload=directorPayload();directorBusy=true;for(const k of ['directorPlan','directorRun'])$(k).disabled=true;try{await refreshDirectorAssets(id);if(bridge()?.state().id!==id)return;directorStatus('Planning with the local director…');const result=await post('/api/projects/'+id+'/director/'+(render?'render':'plan'),payload);if(bridge()?.state().id!==id)return;directorSceneList(result.plan||result);if(!render){directorStatus(result.scenes.length+' scenes planned. '+(result.warnings||[]).join(' '));return;}const job=await runJob(result.job_id,j=>{if(bridge()?.state().id===id)showStatus($('directorStatus'),j);});if(bridge()?.state().id!==id)return;const out=job.outputs;const finalPlan=await api(out.plan);if(bridge()?.state().id!==id)return;directorSceneList(finalPlan);await refreshDirectorAssets(id);if(!currentDirector(id))return;const sources=finalPlan.visual_sources||{};directorStatus('Done · '+out.scenes+' scenes · '+out.cached+' reused · '+(sources.downloaded||0)+' pictures found · '+(out.recorded_scenes||0)+' recordings · '+(out.guided_replays||0)+' guided shots. '+(finalPlan.warnings||[]).join(' '));$('directorResult').replaceChildren(el('video',{controls:true,preload:'metadata',src:out.video,class:'director-proof'}),el('a',{class:'download-btn',href:out.video,download:'',text:'Download directed MP4'}),el('a',{class:'wide-ghost',href:out.plan,download:'',text:'Download scene plan JSON'}),out.captions?el('a',{class:'wide-ghost',href:out.captions,download:'',text:'Download WebVTT captions'}):null);}catch(e){if(currentDirector(id))directorStatus('Director stopped: '+e.message,true);}finally{directorBusy=false;for(const k of ['directorPlan','directorRun'])$(k).disabled=false;}}

let creatorBusy=false,creatorDraftRows=[],creatorSampleURL=null,creatorVoiceTake=null,creatorVoiceRecorder=null;
function creatorVoiceSettings(){const pronunciation=Object.create(null);for(const line of $('creatorPronunciation').value.split(/\r?\n/)){if(!line.trim())continue;const i=line.indexOf('=');if(i<1||!line.slice(i+1).trim())throw new Error('Use one pronunciation per line: word = spoken text');pronunciation[line.slice(0,i).trim()]=line.slice(i+1).trim();}return {delivery:$('creatorDelivery').value||'neutral',pronunciation};}
function playCreatorTake(file){const audio=$('creatorVoiceAudio');audio.pause();if(creatorSampleURL)URL.revokeObjectURL(creatorSampleURL);creatorSampleURL=URL.createObjectURL(file);audio.src=creatorSampleURL;audio.classList.remove('hidden');$('creatorVoice').value='recorded';refreshCreatorStats();creatorMessage('Narration take ready · review and use the exact recorded script.');}
async function recordCreatorVoice(){if(creatorBusy||creatorVoiceRecorder)return;if(!navigator.mediaDevices?.getUserMedia||typeof MediaRecorder==='undefined'){creatorMessage('Microphone recording unavailable here. Import a recorded WAV instead.',true);return;}let stream;creatorBusy=true;creatorButtons(true);try{
 stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:false,noiseSuppression:false,autoGainControl:false},video:false});const type=['audio/webm;codecs=opus','audio/webm','audio/mp4','audio/ogg'].find(t=>MediaRecorder.isTypeSupported(t));if(!type)throw new Error('No supported recording format. Import your take instead.');const recorder=new MediaRecorder(stream,{mimeType:type});let parts=[],bytes=0,failed=false,timer;const stop=()=>{if(recorder.state!=='inactive')recorder.stop();};creatorVoiceRecorder={stop};$('creatorRecordVoice').disabled=true;$('creatorStopVoice').classList.remove('hidden');recorder.addEventListener('dataavailable',e=>{if(e.data.size){bytes+=e.data.size;if(bytes<=100*1024*1024)parts.push(e.data);else{failed=true;stop();}}});recorder.addEventListener('error',()=>{failed=true;stop();});recorder.addEventListener('stop',()=>{clearTimeout(timer);stream.getTracks().forEach(t=>t.stop());creatorVoiceRecorder=null;creatorBusy=false;creatorButtons(false);$('creatorRecordVoice').disabled=false;$('creatorStopVoice').classList.add('hidden');if(failed||!parts.length){creatorMessage('Recording empty or too large.',true);return;}const ext=type.includes('mp4')?'m4a':type.includes('ogg')?'ogg':'webm';creatorVoiceTake=new File(parts,'narration-'+Date.now()+'.'+ext,{type});playCreatorTake(creatorVoiceTake);parts=[];});stream.getAudioTracks().forEach(t=>t.addEventListener('ended',stop,{once:true}));recorder.start(1000);timer=setTimeout(stop,600000);creatorMessage('Recording microphone · stop when finished (10 minute take limit).');
 }catch(e){stream?.getTracks().forEach(t=>t.stop());creatorBusy=false;creatorButtons(false);creatorVoiceRecorder=null;$('creatorRecordVoice').disabled=false;$('creatorStopVoice').classList.add('hidden');creatorMessage('Microphone unavailable: '+e.message,true);}}

function creatorBrief(){return {product:$('creatorProduct').value.trim(),brief:$('creatorBrief').value,facts:$('creatorFacts').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean),target_seconds:Number($('creatorSeconds').value)||90,story:$('creatorStory').value||'tutorial',production_mode:$('creatorProductionMode').value||'plugin'};}
function refreshCreatorStats(){const node=$('creatorScriptStats');if(!node)return;const chapters=$('creatorScript').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);const words=chapters.reduce((n,s)=>n+($('creatorProductionMode').value==='research'?s.split(' | ')[0]:s).split(/\s+/).length,0);const pace=Math.max(.8,Math.min(1.2,Number($('creatorSpeed').value)||1));const factor=({neutral:1,tutorial:.96,energetic:1.07,documentary:.91,presenter:1,cinematic:.97})[$('creatorDelivery').value]||1;const seconds=Math.round(words/(2.35*pace*factor)+chapters.length*.25);node.textContent=words?words+' words · '+chapters.length+' chapters · '+($('creatorVoice').value==='recorded'?'timing from your take':'~'+seconds+'s estimate'):'0 words · Add your script';}
function creatorMessage(message,error=false){const node=$('creatorStatus');node.classList.remove('hidden');node.textContent=message;if(error)toast(message,true);}
function creatorButtons(disabled){for(const id of ['creatorDraft','creatorPrepare','creatorRender'])$(id).disabled=disabled;}
async function draftCreator(){if(creatorBusy)return;creatorBusy=true;creatorButtons(true);try{const result=await post('/api/creator/script',creatorBrief());creatorDraftRows=result.chapters;$('creatorScript').value=result.chapters.map(c=>c.narration+(c.source_url?' | '+c.source_url:'')).join('\n');refreshCreatorStats();creatorMessage('Estimated '+result.estimated_seconds+' seconds · '+(result.warnings||[]).join(' '));}catch(e){creatorMessage(e.message,true);}finally{creatorBusy=false;creatorButtons(false);}}
async function auditionCreator(){if(creatorBusy)return;creatorBusy=true;creatorButtons(true);$('creatorAudition').disabled=true;try{
 if($('creatorVoice').value==='expressive'){creatorMessage('Generating expressive neural sample · optional local model, slower than Kokoro.');}if($('creatorVoice').value==='recorded'){if(!creatorVoiceTake)throw new Error('Record or import your voice first.');playCreatorTake(creatorVoiceTake);await $('creatorVoiceAudio').play().catch(()=>{});return;}
 const first=$('creatorScript').value.trim().split(/\r?\n/)[0];const voiceDirection=first.match(/^\[(reveal|detail|compare|close|steady)\]\s+/i)?.[1]?.toLowerCase();const text=(($('creatorProductionMode').value==='research'?first.split(' | ')[0]:first)?.replace(/^\[(reveal|detail|compare|close|steady)\]\s+/i,'')||'Here is a closer look at '+($('creatorProduct').value.trim()||'your plugin')+'.').slice(0,200);
 const response=await fetch('/api/creator/voice-preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text,voice:$('creatorVoice').value,speed:Number($('creatorSpeed').value)||1,...creatorVoiceSettings(),...(voiceDirection?{voice_direction:voiceDirection}:{})})});
 if(!response.ok){let d;try{d=(await response.json()).detail;}catch{}throw new Error(typeof d==='string'?d:'Voice preview failed');}
 const audio=$('creatorVoiceAudio');audio.pause();if(creatorSampleURL)URL.revokeObjectURL(creatorSampleURL);creatorSampleURL=URL.createObjectURL(await response.blob());audio.src=creatorSampleURL;audio.classList.remove('hidden');creatorMessage('Voice sample · '+(response.headers.get('X-Skelly-Voice')||'local'));await audio.play().catch(()=>{});
 }catch(e){creatorMessage(e.message,true);}finally{creatorBusy=false;creatorButtons(false);$('creatorAudition').disabled=false;}}
async function createVideo(render){if(creatorBusy||directorBusy||song.busy)return;creatorBusy=true;creatorButtons(true);try{
 const text=$('creatorScript').value.trim();const research=$('creatorProductionMode').value==='research';
 const chapters=text?text.split(/\r?\n/).map(s=>s.trim()).filter(Boolean).map(n=>{const cut=research?n.lastIndexOf(' | '):-1;const rawClaim=cut>=0?n.slice(0,cut).trim():n;const direction=rawClaim.match(/^\[(reveal|detail|compare|close|steady)\]\s+/i);const claim=direction?rawClaim.slice(direction[0].length):rawClaim;const url=cut>=0?n.slice(cut+3).trim():'';if(research&&!url)throw new Error('Research chapters need a confirmed claim | https://source');return {...(creatorDraftRows.find(c=>c.narration===claim&&(!research||c.source_url===url))||{title:claim.split(/\s+/).slice(0,5).join(' '),narration:claim,visual_hint:claim.slice(0,200)}),...(research?{source_url:url}:{}),...(direction?{voice_direction:direction[1].toLowerCase()}:{})};}):[];
 const files=Array.from($('creatorFiles').files||[]);if(files.length>40)throw new Error('Use up to 40 visuals.');
 const caps=await api('/api/creator/voices');const requested=$('creatorVoice').value;const selected=requested==='auto'?['kokoro','piper','system','draft'].find(x=>caps[x]):requested;
 if(selected==='recorded'){if(!creatorVoiceTake)throw new Error('Record or import your narration first.');if(!chapters.length)throw new Error('Paste the exact recorded script.');}else if(!selected||!caps[selected])throw new Error(requested==='expressive'?'Configure the optional Chatterbox runtime and local model (see docs/EXPRESSIVE_NARRATION.md). Kokoro remains the fast default.':'That voice is not installed. Choose an available local narrator.');
 const markerText=$('creatorChapterTimes').value.trim();const chapter_starts=markerText?markerText.split(',').map(v=>Number(v.trim())):[];if(chapter_starts.some(v=>!Number.isFinite(v)))throw new Error('Invalid chapter timestamps');
 const payload={...creatorBrief(),...creatorVoiceSettings(),output_fps:Number($('creatorFps')?.value)||null,visual_theme:$('creatorTheme')?.value||'clean',skell_terminology:!!$('creatorSkellTerms')?.checked,chapter_starts,chapters,align_narration:!!$('creatorAlignSpeech')?.checked,voice:selected,speed:Number($('creatorSpeed').value)||1,auto_render:render,preview:false,format:$('creatorFormat').value,visual_roles:files.map(f=>({description:f.name,role:$('creatorRecording').checked&&/\.(mp4|mov|mkv|webm|m4v)$/i.test(f.name)?'plugin_recording':'auto'})),sound_design:true,title_motion:true,title_style:$('creatorTitleStyle').value||'adaptive'};
 const form=new FormData();form.append('payload',JSON.stringify(payload));for(const f of files)form.append('files',f);if(selected==='recorded')form.append('recording',creatorVoiceTake);
 const dry=$('creatorProofBefore').files?.[0],wet=$('creatorProofAfter').files?.[0];
 if(Boolean(dry)!==Boolean(wet))throw new Error('Attach both dry and processed files.');
 if(dry&&wet){payload.proof_start=Number($('creatorProofStart').value);payload.proof_seconds=Number($('creatorProofSeconds').value);form.set('payload',JSON.stringify(payload));form.append('proof_before',dry);form.append('proof_after',wet);}
 creatorMessage('Preparing project with '+selected+' narration…'+(selected==='expressive'?' Native expression can take several minutes on CPU.':''));const result=await api('/api/creator/create',{method:'POST',body:form});
 $('creatorResult').replaceChildren();
 const job=await runJob(result.job_id,j=>showStatus($('creatorStatus'),j));const out=job.outputs||{};
 creatorMessage('Ready · '+selected+' voice'+(selected==='draft'?' (basic synthetic draft)':'')+'. Edit narration and timing before publishing.');
 $('creatorResult').replaceChildren(el('button',{type:'button',class:'wide-ghost',text:'Open editable project',onclick:()=>bridge()?.openSavedProject(result.project_id)}),out.video?el('video',{class:'director-proof',controls:true,src:out.video,preload:'metadata'}):null,out.video?el('a',{class:'download-btn',href:out.video,download:'',text:'Download video'}):null,out.plan?el('a',{class:'wide-ghost',href:out.plan,download:'',text:'Download scene plan'}):null);
 }catch(e){creatorMessage(e.message,true);}finally{creatorBusy=false;creatorButtons(false);}}

function stopPreview() { if (song.stop) { song.stop(); song.stop = null; } }
function previewSegment(start, end) {
  const b = bridge(); const audio = b && b.audio(); if (!audio) return;
  stopPreview();
  const onTime = () => { if (audio.currentTime >= end) { audio.pause(); stopPreview(); } };
  song.stop = () => audio.removeEventListener('timeupdate', onTime);
  audio.addEventListener('timeupdate', onTime);
  audio.currentTime = start; audio.play().catch(() => stopPreview());
}

function pickCard(pick, index) {
  const start = el('input', { type: 'number', step: '0.1', min: '0', value: pick.start.toFixed(1), 'aria-label': 'Start seconds' });
  const end = el('input', { type: 'number', step: '0.1', min: '0', value: pick.end.toFixed(1), 'aria-label': 'End seconds' });
  const hook = el('input', { type: 'text', maxlength: '80', value: pick.hook || '', placeholder: 'Hook text (optional)', 'aria-label': 'Hook text' });
  const include = el('input', { type: 'checkbox', checked: true, 'aria-label': 'Include this Short' });
  const card = el('div', { class: 'auto-card' },
    el('label', { class: 'auto-card-top' }, include, el('b', { text: 'Short ' + (index + 1) }), el('span', { class: 'auto-score', text: 'score ' + pick.score.toFixed(2) })),
    el('small', { class: 'auto-reasons', text: pick.reasons.join(' · ') }),
    el('div', { class: 'auto-times' }, start, el('span', { text: 'to' }), end,
      el('button', { type: 'button', class: 'tiny-btn', text: '▶', title: 'Listen to this section', onclick: () => previewSegment(Number(start.value), Number(end.value)) })),
    hook);
  card.read = () => ({ include: include.checked, start: Number(start.value), end: Number(end.value), hook: hook.value, score: pick.score, reasons: pick.reasons });
  return card;
}
let pickCards = [];
async function findShorts() {
  const b = bridge(); const id = b && b.state().id; if (!id) { toast('Open or upload a song first.', true); return; }
  const button = $('autoFindShorts'); button.disabled = true; button.textContent = 'Analyzing the song…';
  try {
    const { suggestions } = await post('/api/projects/' + id + '/shorts/suggestions', { lines: projectLines(), count: 4 });
    pickCards = suggestions.map(pickCard);
    $('autoShortList').replaceChildren(...pickCards);
    $('autoRenderShorts').classList.toggle('hidden', !pickCards.length);
    if (!pickCards.length) toast('No good Short-length sections were found.', true);
  } catch (e) { toast(e.message, true); }
  finally { button.disabled = false; button.textContent = 'Find the best Shorts in this song'; }
}
async function renderPickedShorts() {
  const b = bridge(); const id = b && b.state().id; if (!id || song.busy) return;
  const chosen = pickCards.map((c) => c.read()).filter((c) => c.include);
  if (!chosen.length) { toast('Tick at least one Short.', true); return; }
  song.busy = true; const button = $('autoRenderShorts'); button.disabled = true;
  const status = $('autoStatus');
  try {
    const { job_id } = await post('/api/projects/' + id + '/shorts/render', {
      segments: chosen, settings: b.state().settings, lines: projectLines() });
    const job = await runJob(job_id, (j) => showStatus(status, j));
    status.textContent = 'Done. ' + job.outputs.shorts.length + ' Short(s) rendered.';
    renderOutputs($('autoResults'), job.outputs.shorts, 'Short', id, null);
  } catch (e) { status.classList.remove('hidden'); status.textContent = 'Render stopped: ' + e.message; toast(e.message, true); }
  finally { song.busy = false; button.disabled = false; }
}

/* ---------- Clip Studio: long video to Shorts ---------- */
const studio = { id: null, timer: null, busy: false, cards: [], caps: null, oneClick: false, selected: null, autoPending: false, openEpoch: 0, uploading: false };
function setStep(name) {
  for (const step of ['clipUploadStep', 'clipProgressStep', 'clipReadyStep']) $(step).classList.toggle('hidden', step !== name);
}
function closeStudio() { if(studio.autoPending||studio.busy){toast('Finish or cancel the current edit before leaving.',true);return false;} clearTimeout(watch.timer); clearTimeout(studio.timer); studio.timer = null; ++studio.openEpoch; studio.uploading=false; $('clipStudio').classList.add('hidden'); return true; }
async function loadCaps() {
  if (studio.caps) return studio.caps;
  try { studio.caps = await api('/api/clips/capabilities'); } catch (e) { studio.caps = {}; }
  const ai = $('clipUseAi'); ai.disabled = !studio.caps.ai_rerank;
  if (!studio.caps.ai_rerank) ai.checked = false;
  const watchBox = $('watchBox'); if (watchBox) watchBox.classList.toggle('hidden', !studio.caps.watch);
  paintClipLangs();
  if (studio.caps.max_source_mb) $('clipLimitNote').textContent = 'MP4, MOV, MKV, WebM · up to ' + studio.caps.max_source_mb + ' MB / ' + studio.caps.max_source_minutes + ' min';
  return studio.caps;
}
const clipLangInputs = [];
function paintClipLangs() {
  const box = $('clipLangs'); if (!box) return;
  clipLangInputs.length = 0;
  const on = !!(studio.caps && studio.caps.ai_text);
  box.classList.toggle('hidden', !on);
  if (!on) { box.replaceChildren(); return; }
  box.replaceChildren(el('b', { text: 'Also make translated copies (up to 3)' }), el('div', { class: 'lang-grid' },
    ...Object.entries(studio.caps.languages || {}).map(([code, name]) => {
      const input = el('input', { type: 'checkbox', value: code }); clipLangInputs.push(input);
      return el('label', { class: 'lang-chip' }, input, name);
    })));
}
async function openStudio(id,oneClick=false) {
  if(studio.autoPending||studio.busy)return;
  const epoch=++studio.openEpoch;clearTimeout(studio.timer);studio.timer=null;studio.uploading=false;studio.id=id||null;
  studio.oneClick=oneClick;studio.selected=null;clearSuggestion();$('aeInstruction').value='';
  $('clipStudio').classList.toggle('one-click-edit',oneClick);
  $('clipUploadHelp').textContent=oneClick?'Automatically analyzes and edits your video. Creates a new export; the original stays unchanged.':'Clips are chosen from the transcript, loudness and scene changes. You approve every clip before anything is exported.';
  if(oneClick)$('clipUseAi').checked=false;
  $('clipStudioTitle').textContent=oneClick?'Auto-edit a video':'Long video to Shorts';
  $('clipOneClick').classList.toggle('hidden',!oneClick);
  $('clipSelectedName').textContent='Choose a video to edit.';$('clipEditNow').disabled=true;
  $('clipPickTitle').textContent=oneClick?'Choose a video to edit':'Choose a video to clip';
  $('autoEditResults').replaceChildren();$('autoEditStatus').classList.add('hidden');
  $('clipStudio').classList.remove('hidden');
  await loadCaps();
  if(epoch!==studio.openEpoch)return;
  if (studio.caps.watch) refreshWatch();
  refreshPresets();
  if (id) { studio.id = id; attach(); } else { studio.id = null; setStep('clipUploadStep'); }
}
async function uploadSource(file) {
  if (!file || studio.uploading) return;
  const epoch=studio.openEpoch;studio.uploading=true;
  setStep('clipProgressStep'); $('clipProgressTitle').textContent = 'Uploading ' + file.name; $('clipMeter').style.width = '4%';
  const form = new FormData();
  form.append('file', file); form.append('language', $('clipLanguage').value);
  form.append('keep_fillers', $('clipKeepFillers') && $('clipKeepFillers').checked ? 'true' : 'false');
  form.append('recognition', $('clipRecognition').value); form.append('use_ai', $('clipUseAi').checked ? 'true' : 'false');
  try { const made = await api('/api/clip-sources', { method: 'POST', body: form }); if(epoch!==studio.openEpoch)return;studio.id = made.id; attach(epoch); }
  catch (e) { if(epoch===studio.openEpoch){studio.autoPending=false;toast(e.message, true); setStep('clipUploadStep');} }
  finally{if(epoch===studio.openEpoch)studio.uploading=false;}
}
async function attach(epoch=studio.openEpoch) {
  if(epoch!==studio.openEpoch)return;
  clearTimeout(studio.timer);
  const id = studio.id; if (!id) return;
  let project;
  try { project=await api('/api/projects/' + id); }
  catch(e){if(epoch===studio.openEpoch&&studio.id===id){toast(e.message,true);studio.timer=setTimeout(()=>attach(epoch),4000);}return;}
  if(epoch!==studio.openEpoch||studio.id!==id)return;
  try {
    $('clipStudioTitle').textContent = project.title || 'Long video to Shorts';
    if (project.status === 'ready') { showReady(project); if(studio.autoPending){studio.autoPending=false;applyAutoEdit({trim_silence:true,loudness:true,captions:true,zoom:'subtle',shorts:0,voice_cleanup:'light',fillers:'off'});await runAutoEdit();} return; }
    if (project.status === 'failed') { studio.autoPending=false;setStep('clipUploadStep'); toast(project.clip_error || 'Could not analyze this video.', true); return; }
    setStep('clipProgressStep');
    const analyzing = project.status === 'analyzing';
    $('clipProgressTitle').textContent = analyzing ? 'Finding the best moments…' : 'Transcribing speech…';
    $('clipMeter').style.width = (analyzing ? 96 : Math.max(4, Number(project.transcription_progress) || 4)) + '%';
    $('clipProgressNote').textContent = analyzing ? 'Scoring transcript, loudness and scene changes.' : 'Progress measures analyzed audio, not time remaining.';
    studio.timer = setTimeout(()=>attach(epoch), 1500);
  } catch (e) { studio.autoPending=false; $('clipProgressTitle').textContent='Could not display this project. Reopen it to retry.'; toast(e.message,true); }
}
function clipCard(clip, index) {
  const src = '/api/projects/' + studio.id + '/source';
  const start = el('input', { type: 'number', step: '0.1', min: '0', value: clip.start.toFixed(1), 'aria-label': 'Start seconds' });
  const end = el('input', { type: 'number', step: '0.1', min: '0', value: clip.end.toFixed(1), 'aria-label': 'End seconds' });
  const video = el('video', { controls: true, preload: 'metadata', src: src + '#t=' + clip.start + ',' + clip.end });
  const retarget = () => { video.src = src + '#t=' + Number(start.value) + ',' + Number(end.value); };
  start.addEventListener('change', retarget); end.addEventListener('change', retarget);
  const hook = el('input', { type: 'text', maxlength: '80', value: clip.hook || '', 'aria-label': 'Hook text' });
  const title = el('input', { type: 'text', maxlength: '100', value: clip.title || '', 'aria-label': 'Title' });
  const desc = el('textarea', { rows: '3', maxlength: '500', 'aria-label': 'Description' }); desc.value = clip.description || '';
  const tags = el('input', { type: 'text', value: (clip.tags || []).join(', '), 'aria-label': 'Tags' });
  const include = el('input', { type: 'checkbox', checked: index < 3, 'aria-label': 'Include this clip' });
  include.addEventListener('change', updateRenderCount);
  const card = el('div', { class: 'clip-card' }, video,
    el('label', { class: 'auto-card-top' }, include, el('b', { text: 'Clip ' + (index + 1) }), el('span', { class: 'auto-score', text: 'score ' + clip.score.toFixed(2) })),
    el('small', { class: 'auto-reasons', text: (clip.reasons || []).join(' · ') }),
    el('div', { class: 'auto-times' }, start, el('span', { text: 'to' }), end),
    el('label', { class: 'clip-field' }, 'Hook (first 1.5 s)', hook), ideaRow(clip, hook, title),
    el('label', { class: 'clip-field' }, 'Title', title),
    el('label', { class: 'clip-field' }, 'Description', desc), el('label', { class: 'clip-field' }, 'Tags', tags));
  card.read = () => ({ include: include.checked, start: Number(start.value), end: Number(end.value), hook: hook.value, title: title.value,
    description: desc.value, tags: tags.value.split(',').map((t) => t.trim()).filter(Boolean), score: clip.score, reasons: clip.reasons || [] });
  return card;
}
function updateRenderCount() {
  const n = studio.cards.filter((c) => c.read().include).length;
  $('clipRender').textContent = 'Render selected (' + n + ')'; $('clipRender').disabled = !n || studio.busy;
}
function showCards(suggestions) {
  studio.cards = suggestions.map(clipCard);
  $('clipCards').replaceChildren(...studio.cards);
  updateRenderCount();
}
function showReady(project) {
  seqClear();
  clearTimeline();$('timelineAssetList').textContent='';
  setStep('clipReadyStep'); showCards(project.clip_suggestions || []);
  if (!(project.clip_suggestions || []).length) toast('No clip-length sections were found. Try a lower minimum.', true);
}
async function regenerate() {
  const button = $('clipRegen'); button.disabled = true;
  try {
    const { suggestions } = await post('/api/projects/' + studio.id + '/clips/suggestions', {
      count: Number($('clipSuggestCount').value), min_seconds: Number($('clipMin').value), max_seconds: Number($('clipMax').value),
      use_ai: $('clipUseAi').checked });
    showCards(suggestions);
  } catch (e) { toast(e.message, true); } finally { button.disabled = false; }
}
async function renderClips() {
  const chosen = studio.cards.map((c) => c.read()).filter((c) => c.include);
  if (!chosen.length || studio.busy) return;
  studio.busy = true; updateRenderCount();
  const status = $('clipStatus');
  try {
    const { job_id } = await post('/api/projects/' + studio.id + '/clips/render', { clips: chosen, reframe: $('clipReframe').value,
      polish: { loudness: $('clipLoud').checked, trim_silence: $('clipTrim').checked, watermark: $('clipWatermark').checked },
      languages: clipLangInputs.filter((i) => i.checked).map((i) => i.value).slice(0, 3) });
    const job = await runJob(job_id, (j) => showStatus(status, j));
    status.textContent = 'Done. ' + job.outputs.clips.length + ' clip(s) rendered.';
    renderOutputs($('clipResults'), job.outputs.clips, 'Clip', studio.id, null);
    $('clipResults').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (e) { status.classList.remove('hidden'); status.textContent = 'Render stopped: ' + e.message; toast(e.message, true); }
  finally { studio.busy = false; updateRenderCount(); }
}


/* ---------- Hook ideas (AI, opt-in) ---------- */
function ideaRow(clip, hookInput, titleInput) {
  const chips = el('div', { class: 'idea-chips' });
  const button = el('button', { type: 'button', class: 'tiny-btn', text: 'Hook ideas', onclick: async () => {
    button.disabled = true; button.textContent = 'Thinking…';
    try {
      const { variants } = await post('/api/projects/' + studio.id + '/clips/variants', { text: clip.text || clip.hook || '', count: 3 });
      chips.replaceChildren(...variants.map((v) => el('button', { type: 'button', class: 'idea-chip', title: v.title, text: v.hook,
        onclick: () => { hookInput.value = v.hook; titleInput.value = v.title; } })));
    } catch (e) { toast(e.message, true); } finally { button.disabled = false; button.textContent = 'Hook ideas'; }
  } });
  const row = el('div', { class: 'idea-row' }, button, chips);
  if (!(studio.caps && studio.caps.ai_text)) row.classList.add('hidden');
  return row;
}

/* ---------- Brand kit ---------- */
const ASSETS = [['Music', 'has_music'], ['Intro', 'has_intro'], ['Outro', 'has_outro']];
function fillBrand(b) {
  $('brName').value = b.name; $('brFont').value = b.font;
  $('brAccent').value = b.accent.toLowerCase(); $('brBg').value = b.bg.toLowerCase(); $('brText').value = b.text.toLowerCase();
  $('brWmOn').checked = b.watermark.enabled; $('brWmPos').value = b.watermark.position;
  $('brWmOpacity').value = b.watermark.opacity; $('brWmSize').value = b.watermark.size;
  $('brEcOn').checked = b.endcard.enabled; $('brEcSecs').value = b.endcard.seconds;
  $('brEcTitle').value = b.endcard.title; $('brEcSub').value = b.endcard.subtitle; $('brEcUrl').value = b.endcard.url;
  const img = $('brLogoImg');
  if (b.has_logo) img.setAttribute('src', '/api/brand/logo?v=' + Date.now());
  img.classList.toggle('hidden', !b.has_logo); $('brLogoClear').classList.toggle('hidden', !b.has_logo);
  $('brLogoPick').textContent = b.has_logo ? 'Replace logo' : 'Upload logo';
  for (const [kind, key] of ASSETS) {
    $('br' + kind + 'Name').textContent = b[key] ? 'Added' : 'None';
    $('br' + kind + 'Clear').classList.toggle('hidden', !b[key]); $('br' + kind + 'Pick').textContent = b[key] ? 'Replace' : 'Choose';
  }
  $('brMusicVol').value = b.audio.music_volume; $('brSfxVol').value = b.audio.sfx_volume;
}
function readBrand() {
  return { name: $('brName').value, font: $('brFont').value, accent: $('brAccent').value, bg: $('brBg').value, text: $('brText').value,
    watermark: { enabled: $('brWmOn').checked, position: $('brWmPos').value, opacity: Number($('brWmOpacity').value), size: Number($('brWmSize').value) },
    audio: { music_volume: Number($('brMusicVol').value), sfx_volume: Number($('brSfxVol').value) },
    endcard: { enabled: $('brEcOn').checked, seconds: Number($('brEcSecs').value), title: $('brEcTitle').value, subtitle: $('brEcSub').value, url: $('brEcUrl').value } };
}
async function openBrand() {
  try { const { brand } = await api('/api/brand'); fillBrand(brand); $('brandModal').classList.remove('hidden'); refreshBroll(); }
  catch (e) { toast(e.message, true); }
}
async function saveBrand() {
  try { const { brand } = await api('/api/brand', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ brand: readBrand() }) });
    fillBrand(brand); $('brandModal').classList.add('hidden'); toast('Brand kit saved'); }
  catch (e) { toast(e.message, true); }
}
// After a server-side change (logo or clips), show the new file flags but keep whatever the person has typed.
function keepDraft(brand) { fillBrand({ ...brand, ...readBrand(), has_logo: brand.has_logo, has_music: brand.has_music,
  has_intro: brand.has_intro, has_outro: brand.has_outro }); }
async function uploadAsset(kind, file) {
  if (!file) return;
  const form = new FormData(); form.append('file', file);
  try { const { brand } = await api('/api/brand/asset/' + kind, { method: 'POST', body: form }); keepDraft(brand); toast('Saved'); }
  catch (e) { toast(e.message, true); }
}
async function clearAsset(kind) {
  try { const { brand } = await api('/api/brand/asset/' + kind, { method: 'DELETE' }); keepDraft(brand); }
  catch (e) { toast(e.message, true); }
}
async function uploadLogo(file) {
  if (!file) return;
  const form = new FormData(); form.append('file', file);
  try { const { brand } = await api('/api/brand/logo', { method: 'POST', body: form }); keepDraft(brand); }
  catch (e) { toast(e.message, true); }
}
async function clearLogo() {
  try { const { brand } = await api('/api/brand/logo', { method: 'DELETE' }); keepDraft(brand); }
  catch (e) { toast(e.message, true); }
}

/* ---------- Auto-edit (the one-button video editor) ---------- */
function labeledText(title, text, multiline) {
  const field = multiline ? el('textarea', { rows: '7', readonly: true }) : el('input', { type: 'text', readonly: true });
  field.value = text;
  return el('div', { class: 'ae-field' }, el('div', { class: 'ae-field-head' }, el('b', { text: title }), copyButton('Copy', () => field.value)), field);
}
function translateBox(id) {
  const box = el('div', { class: 'translate-box' }, el('b', { text: 'Reach more viewers: translate captions' }));
  if (!(studio.caps && studio.caps.ai_text)) {
    box.append(el('small', { text: 'Translated captions need ANTHROPIC_API_KEY on this computer. The original SRT and VTT files above work on YouTube as they are.' }));
    return box;
  }
  const inputs = [];
  const checks = Object.entries(studio.caps.languages || {}).map(([code, name]) => {
    const input = el('input', { type: 'checkbox', value: code }); inputs.push(input);
    return el('label', { class: 'lang-chip' }, input, name);
  });
  const status = el('div', { class: 'render-status hidden', role: 'status' });
  const out = el('div', { class: 'translate-files' });
  const go = el('button', { type: 'button', class: 'ghost-btn', text: 'Translate selected (up to 6)', onclick: async () => {
    const langs = inputs.filter((i) => i.checked).map((i) => i.value);
    if (!langs.length) { toast('Pick at least one language.', true); return; }
    go.disabled = true;
    try {
      const { job_id } = await post('/api/projects/' + id + '/translate', { languages: langs });
      const job = await runJob(job_id, (j) => showStatus(status, j));
      status.textContent = 'Done.';
      out.replaceChildren(...job.outputs.files.map((f) => el('div', { class: 'translate-file' }, el('span', { text: f.language }),
        el('a', { class: 'tiny-btn', href: f.srt, download: '', text: 'SRT' }), el('a', { class: 'tiny-btn', href: f.vtt, download: '', text: 'VTT' }))));
    } catch (e) { status.classList.remove('hidden'); status.textContent = 'Translation stopped: ' + e.message; toast(e.message, true); }
    finally { go.disabled = false; }
  } });
  box.append(el('div', { class: 'lang-grid' }, ...checks), go, status, out);
  return box;
}
function extrasLine(x) {
  if (!x) return null;
  const bits = [];
  if (x.intro_clip) bits.push('your intro clip'); if (x.intro_card) bits.push('a title card');
  if (x.lower_thirds) bits.push(x.lower_thirds + ' chapter title' + (x.lower_thirds === 1 ? '' : 's'));
  if (x.callouts) bits.push(x.callouts + ' callout' + (x.callouts === 1 ? '' : 's'));
  if (x.sfx) bits.push(x.sfx + ' sound effect' + (x.sfx === 1 ? '' : 's'));
  if (x.music) bits.push('background music'); if (x.outro_clip) bits.push('your outro clip');
  return el('div', { class: 'auto-result' }, el('strong', { text: 'Added automatically' }),
    el('small', { class: 'auto-reasons', text: bits.length ? bits.join(' · ') : 'Nothing extra was needed for this video.' }));
}
const AE_FIELDS = [ // [option name, element id, kind]
  ['trim_silence', 'aeTrim', 'check'], ['loudness', 'aeLoud', 'check'], ['watermark', 'aeWatermark', 'check'], ['endcard', 'aeEndcard', 'check'],
  ['captions', 'aeCaptions', 'check'], ['zoom', 'aeZoom', 'text'], ['resolution', 'aeRes', 'text'], ['shorts', 'aeShorts', 'number'],
  ['sfx', 'aeSfx', 'check'], ['callouts', 'aeCallouts', 'check'], ['chapter_titles', 'aeTitles', 'check'], ['music', 'aeMusic', 'check'],
  ['intro_outro', 'aeIntroOutro', 'check'], ['intro_card', 'aeIntroCard', 'check'], ['voice_cleanup', 'aeVoice', 'text'],
  ['fillers', 'aeFillers', 'text'], ['zoom_mode', 'aeZoomMode', 'text'], ['broll', 'aeBroll', 'check']];
function readAutoEdit() {
  const out = {};
  for (const [key, id, kind] of AE_FIELDS) { const n = $(id); out[key] = kind === 'check' ? !!n.checked : kind === 'number' ? Number(n.value) : n.value; }
  return out;
}
function applyAutoEdit(options) {
  for (const [key, id, kind] of AE_FIELDS) {
    if (!(key in options)) continue;
    const n = $(id); if (kind === 'check') n.checked = !!options[key]; else n.value = String(options[key]);
  }
}

let suggestedEdit=null, suggestionTicket=0, modelTicket=0;
function clearSuggestion(){
  suggestedEdit=null;++suggestionTicket;
  $('aeApplySuggestion').classList.add('hidden');
  $('aeSuggested').textContent='';
}
async function detectEditModels(){
  const ticket=++modelTicket,select=$('aeInstructionModel'),previous=select.value;
  try{
    const info=await api('/api/creator/writing-models');
    if(ticket!==modelTicket)return;
    select.replaceChildren(el('option',{value:'',text:'Direct editing (no model)'}),...(info.models||[]).map(m=>el('option',{value:m.name,text:m.name})));
    if((info.models||[]).some(m=>m.name===previous))select.value=previous;
    $('aeModelStatus').textContent=info.connected?(info.models.length?'Select an installed local model for broader instructions.':'Ollama is running; no installed models detected.'):'Local model not connected. Direct settings remain available.';
  }catch(e){if(ticket===modelTicket)$('aeModelStatus').textContent='Model detection unavailable. Direct editing remains available.';}
}
async function previewVideoInstruction(){
  if(studio.busy||!studio.id)return;
  clearSuggestion();const ticket=suggestionTicket,id=studio.id,original=readAutoEdit();
  const instruction=$('aeInstruction').value.trim();
  if(!instruction){$('aeSuggested').textContent='Enter an editing instruction.';return;}
  $('aeSuggest').disabled=true;
  try{
    const reply=await post('/api/creator/video-edit-instruction',{current:original,instruction,model:$('aeInstructionModel').value});
    if(ticket!==suggestionTicket||id!==studio.id)return;
    suggestedEdit={...reply,original,id};
    $('aeSuggested').textContent=reply.changes.map(c=>c.setting.replaceAll('_',' ')+': '+String(c.before)+' → '+String(c.after)).join(' · ');
    $('aeApplySuggestion').classList.remove('hidden');
  }catch(e){if(ticket===suggestionTicket)$('aeSuggested').textContent=e.message;}
  finally{$('aeSuggest').disabled=false;}
}
function applyVideoSuggestion(){
  if(studio.busy||!suggestedEdit)return;
  if(suggestedEdit.id!==studio.id||JSON.stringify(readAutoEdit())!==JSON.stringify(suggestedEdit.original)){
    clearSuggestion();$('aeSuggested').textContent='Settings changed. Preview the instruction again.';return;
  }
  applyAutoEdit(suggestedEdit.settings);clearSuggestion();
  $('aePreset').value='';$('aeSuggested').textContent='Settings applied. Press Auto-edit this video to render.';
}

/* ---------- Presets: one-click bundles of the auto-edit options ---------- */
const presets = { list: [] };
async function refreshPresets(select) {
  const box = $('aePreset'); if (!box) return;
  try { presets.list = (await api('/api/presets')).presets || []; } catch (e) { return; }
  box.replaceChildren(el('option', { value: '', text: 'Custom (my own settings)' }),
    ...presets.list.map((p) => el('option', { value: p.name, text: p.name + (p.builtin ? '' : ' (mine)') })));
  box.value = select || '';
  $('aePresetDelete').classList.toggle('hidden', !presets.list.some((p) => p.name === box.value && !p.builtin));
}
function pickPreset() {
  const name = $('aePreset').value; const found = presets.list.find((p) => p.name === name);
  if (found) applyAutoEdit(found.options);
  $('aePresetDelete').classList.toggle('hidden', !found || found.builtin);
}
async function savePreset() {
  const name = $('aePresetName').value.trim();
  if (!name) { toast('Type a name for this preset first.', true); return; }
  try {
    await send('PUT', '/api/presets/' + encodeURIComponent(name), { options: readAutoEdit() });
    $('aePresetName').value = ''; await refreshPresets(name); toast('Preset saved');
  } catch (e) { toast(e.message, true); }
}
async function deletePreset() {
  const name = $('aePreset').value; if (!name) return;
  try { await send('DELETE', '/api/presets/' + encodeURIComponent(name)); await refreshPresets(''); toast('Preset removed'); }
  catch (e) { toast(e.message, true); }
}

/* ---------- Post text for every platform ---------- */
const PLATFORMS = { youtube_shorts: 'YouTube Shorts', tiktok: 'TikTok', instagram: 'Instagram', x: 'X' };
function postsBox(posts, yt, id) {
  const box = el('div', { class: 'auto-result posts-box' }, el('strong', { text: 'Post text for each platform' }));
  const tabs = el('div', { class: 'make-tabs' }); let buttons = []; const area = el('textarea', { rows: '7', readonly: true }); const count = el('small', { class: 'auto-reasons' });
  let current = posts; let activeKey = null;
  const show = (key) => {
    const p = current[key]; area.value = p.text; count.textContent = p.chars !== undefined ? p.chars + ' of ' + p.limit + ' characters' : '';
    for (const b of buttons) b.node.classList.toggle('active', b.key === key);
    activeKey = key;
  };
  const paint = () => {
    buttons = Object.keys(current).map((key) => ({ key, node: el('button', { type: 'button', class: 'make-tab',
      text: PLATFORMS[key] || key, onclick: () => show(key) }) }));
    tabs.replaceChildren(...buttons.map((b) => b.node));
    show(activeKey && current[activeKey] ? activeKey : Object.keys(current)[0]);
  };
  const actions = el('div', { class: 'auto-actions' }, copyButton('Copy', () => area.value));
  box.append(tabs, area, count, actions);
  if (studio.caps && studio.caps.ai_text) {
    const ai = el('button', { type: 'button', class: 'tiny-btn', text: 'Rewrite with AI', onclick: async () => {
      ai.disabled = true;
      try { current = (await post('/api/projects/' + id + '/posts', { title: yt.title, text: yt.description, tags: yt.tags || [], use_ai: true })).posts; paint(); }
      catch (e) { toast(e.message, true); } finally { ai.disabled = false; }
    } });
    actions.append(ai);
  }
  paint();
  return box;
}

function renderAutoEdit(out, id) {
  const yt = out.youtube; const box = $('autoEditResults');
  const chapters = (yt.chapters || []).length ? yt.chapters.map((c) => Math.floor(c.start / 60) + ':' + String(Math.round(c.start % 60)).padStart(2, '0') + ' ' + c.title).join('\n') : '';
  box.replaceChildren(
    el('div', { class: 'auto-result' },
      el('strong', { text: 'Finished video · ' + clock(out.seconds) + (out.removed_seconds > 0 ? ' · removed ' + out.removed_seconds + ' s of dead air' : '') }),
      el('video', { controls: true, preload: 'metadata', src: out.video }),
      el('div', { class: 'auto-actions' }, el('a', { class: 'download-btn', href: out.video, download: '', text: 'Download video' }))),
    extrasLine(out.extras),
    el('div', { class: 'auto-result' }, el('strong', { text: 'Thumbnail' }),
      el('img', { class: 'ae-thumb', src: out.thumbnail, alt: 'Generated thumbnail' }),
      el('div', { class: 'auto-actions' }, el('a', { class: 'tiny-btn', href: out.thumbnail, download: '', text: 'Download thumbnail' }))),
    el('div', { class: 'auto-result' }, el('strong', { text: 'YouTube upload text' }),
      labeledText('Title', yt.title, false), labeledText('Description (with chapters)', yt.description, true),
      labeledText('Tags', (yt.tags || []).join(', '), false),
      chapters ? el('small', { class: 'auto-reasons', text: (yt.chapters.length) + ' chapters found.' }) : el('small', { class: 'auto-reasons', text: 'No chapters: the video is too short or has no clear topic changes.' }),
      el('div', { class: 'auto-actions' }, el('a', { class: 'tiny-btn', href: yt.file, download: '', text: 'Download as .txt' }))),
    out.posts && Object.keys(out.posts).length ? postsBox(out.posts, yt, id) : null,
    el('div', { class: 'auto-result' }, el('strong', { text: 'Captions (' + out.cues + ')' }),
      el('div', { class: 'auto-actions' }, el('a', { class: 'tiny-btn', href: out.captions.srt, download: '', text: 'SRT' }), el('a', { class: 'tiny-btn', href: out.captions.vtt, download: '', text: 'VTT' })),
      translateBox(id)));
  if (window.SkellyMake && window.SkellyMake.extras) for (const node of window.SkellyMake.extras(out, id)) box.append(node);
  if (out.shorts && out.shorts.length) {
    const wrap = el('div', { class: 'auto-results' }); box.append(el('strong', { class: 'ae-shorts-title', text: 'Shorts' }), wrap);
    renderOutputs(wrap, out.shorts, 'Short', id, null);
  } else {
    box.append(el('a', { class: 'download-btn', href: '/api/projects/' + id + '/bundle.zip', text: 'Download everything (.zip)' }));
  }
}
async function runAutoEdit() {
  if (studio.busy || !studio.id) return;
  studio.busy = true; const button = $('autoEditRun'); button.disabled = true;
  const status = $('autoEditStatus');
  try {
    const { job_id } = await post('/api/projects/' + studio.id + '/autoedit', readAutoEdit());
    const job = await runJob(job_id, (j) => showStatus(status, j));
    status.textContent = 'Done. Your video, thumbnail and upload text are ready.';
    renderAutoEdit(job.outputs, studio.id);
  } catch (e) { status.classList.remove('hidden'); status.textContent = 'Auto-edit stopped: ' + e.message; toast(e.message, true); }
  finally { studio.busy = false; button.disabled = false; }
}

/* ---------- Transcript proofreading ---------- */
const proof = { rows: [], words: 0 };
async function openProof() {
  if (!studio.id) return;
  try {
    const data = await api('/api/projects/' + studio.id + '/transcript');
    paintProof(data); $('proofModal').classList.remove('hidden');
  } catch (e) { toast(e.message, true); }
}
function paintProof(data) {
  proof.words = data.words;
  $('proofSummary').textContent = data.uncertain.length
    ? data.uncertain.length + ' word(s) the speech recognizer was unsure about. Fix any that are wrong; leave the rest.'
    : 'Nothing looks uncertain. Use find and replace below for names the recognizer keeps getting wrong.';
  proof.rows = data.uncertain.map((u) => {
    const input = el('input', { type: 'text', maxlength: '80', value: u.text, 'aria-label': 'Correction for ' + u.text });
    return { i: u.i, original: u.text, input, node: el('div', { class: 'proof-row' },
      el('small', { class: 'auto-reasons', text: '…' + [u.before, '[' + u.text + ']', u.after].filter(Boolean).join(' ') + '… · ' + clock(u.start) }), input) };
  });
  $('proofList').replaceChildren(...proof.rows.map((r) => r.node));
}
async function applyProof() {
  const edits = proof.rows.filter((r) => r.input.value.trim() !== r.original).map((r) => ({ i: r.i, text: r.input.value.trim() }));
  const find = $('proofFind').value.trim(); const replace = [];
  if (find) replace.push({ find, with: $('proofWith').value.trim(), case: false });
  if (!edits.length && !replace.length) { toast('Nothing to change yet.', true); return; }
  const button = $('proofApply'); button.disabled = true;
  try {
    const res = await post('/api/projects/' + studio.id + '/transcript', { edits, replace });
    paintProof({ words: proof.words, uncertain: res.uncertain });
    $('proofFind').value = ''; $('proofWith').value = '';
    if (res.suggestions) showCards(res.suggestions);
    toast(res.changed ? res.changed + ' word(s) corrected. Clip picks were refreshed.' : 'No matching words were found.');
  } catch (e) { toast(e.message, true); } finally { button.disabled = false; }
}

/* ---------- B-roll library (inside the brand kit) ---------- */
async function refreshBroll() {
  const list = $('brBrollList'); if (!list) return;
  try {
    const { clips: items, max } = await api('/api/brand/broll');
    $('brBrollCount').textContent = items.length + ' of ' + max;
    list.replaceChildren(...items.map((c) => {
      const kw = el('input', { type: 'text', value: c.keywords.join(', '), maxlength: '200', 'aria-label': 'Keywords for ' + c.name });
      return el('div', { class: 'broll-row' }, el('b', { text: c.name }), el('small', { text: c.duration + ' s' }), kw,
        el('button', { type: 'button', class: 'tiny-btn', text: 'Save', onclick: async () => {
          try { await send('PUT', '/api/brand/broll/' + encodeURIComponent(c.name), { keywords: kw.value.split(',').map((x) => x.trim()).filter(Boolean) }); toast('Keywords saved'); }
          catch (e) { toast(e.message, true); } } }),
        el('button', { type: 'button', class: 'tiny-btn', text: 'Remove', onclick: async () => {
          try { await api('/api/brand/broll/' + encodeURIComponent(c.name), { method: 'DELETE' }); refreshBroll(); } catch (e) { toast(e.message, true); } } }));
    }));
  } catch (e) { /* the library is optional */ }
}
async function uploadBroll(file) {
  if (!file) return;
  const form = new FormData(); form.append('file', file); form.append('keywords', $('brBrollKeywords').value);
  try { await api('/api/brand/broll', { method: 'POST', body: form }); $('brBrollKeywords').value = ''; await refreshBroll(); toast('Clip added'); }
  catch (e) { toast(e.message, true); }
}

/* ---------- Audio-reactive lyric video ---------- */
async function runSongVisualizer() {
  const b = bridge(); const id = b && b.state().id;
  if (!id) { toast('Open or upload a song first.', true); return; }
  if (song.busy) return;
  song.busy = true; const button = $('autoVizBtn'); button.disabled = true; const status = $('autoStatus');
  try {
    const { job_id } = await post('/api/projects/' + id + '/visualizer', { style: $('autoVizStyle').value, lyrics: true });
    const job = await runJob(job_id, (j) => showStatus(status, j));
    status.textContent = 'Done. Your audio-reactive video is ready.';
    $('autoResults').replaceChildren(el('div', { class: 'auto-result' }, el('strong', { text: job.outputs.lyrics ? 'Audio-reactive lyric video' : 'Music visualizer' }),
      el('video', { controls: true, preload: 'metadata', src: job.outputs.video }),
      el('a', { class: 'download-btn', href: job.outputs.video, download: '', text: 'Download video' })));
  } catch (e) { status.classList.remove('hidden'); status.textContent = 'Visualizer stopped: ' + e.message; toast(e.message, true); }
  finally { song.busy = false; button.disabled = false; }
}

/* ---------- Watch folder (desktop app only) ---------- */
const watch = { timer: null };
function paintWatch(s) {
  $('watchStart').classList.toggle('hidden', s.running); $('watchStop').classList.toggle('hidden', !s.running);
  const lines = (s.events || []).slice(-8).map((e) => new Date(e.time * 1000).toLocaleTimeString() + '  ' + e.message);
  if (s.busy) lines.push('Working on ' + s.busy + '…');
  $('watchLog').textContent = lines.join('\n');
  clearTimeout(watch.timer);
  if (s.running) watch.timer = setTimeout(refreshWatch, 3000);
}
async function refreshWatch() { try { paintWatch(await api('/api/watch/status')); } catch (e) { /* offline: try again on next open */ } }
async function startWatch() {
  try {
    paintWatch(await post('/api/watch/start', { folder: $('watchFolder').value.trim(), out: $('watchOut').value.trim(),
      options: { shorts: Number($('watchShorts').value) } }));
  } catch (e) { toast(e.message, true); }
}
async function stopWatch() { try { paintWatch(await post('/api/watch/stop', {})); } catch (e) { toast(e.message, true); } }

/* ---------- wiring (every element is optional so a page without them still loads) ---------- */
const on = (id, type, fn) => { const node = $(id); if (node) node.addEventListener(type, fn); };
on('autoRunBtn', 'click', runAutopilot);
on('directorAssets','change',uploadDirectorAssets);
on('directorRefreshAssets','click',refreshCurrentDirector);
on('directorCapture','click',captureDirector);
on('creatorVoiceFile','change',()=>{const f=$('creatorVoiceFile').files?.[0];if(f){creatorVoiceTake=f;playCreatorTake(f);}});
on('creatorRecordVoice','click',recordCreatorVoice);
on('creatorStopVoice','click',()=>creatorVoiceRecorder?.stop());
on('creatorProductionMode','change',()=>{$('creatorModeHint').textContent=$('creatorProductionMode').value==='research'?'Enter one confirmed claim | https://source per line. Sources are supplied by you, not independently verified.':'Use actual captures and confirmed product facts.';});
on('creatorScript','input',refreshCreatorStats);
on('creatorSpeed','input',refreshCreatorStats);
on('creatorDelivery','change',refreshCreatorStats);
on('creatorVoice','change',refreshCreatorStats);
on('creatorDraft','click',draftCreator);
on('creatorAudition','click',auditionCreator);
on('creatorPrepare','click',()=>createVideo(false));
on('creatorRender','click',()=>createVideo(true));
on('directorCaptureStop','click',()=>directorRecording?.stop());
on('directorPlan','click',()=>runDirector(false));
on('directorRun','click',()=>runDirector(true));
on('autopilotFromReview', 'click', runAutopilot);
on('autoFindShorts', 'click', findShorts);
on('autoRenderShorts', 'click', renderPickedShorts);
on('openClipStudio', 'click', () => openStudio(null));
on('openAutoEditWelcome','click',()=>openStudio(null,true));
on('clipStudioClose', 'click', ()=>{if(closeStudio())bridge()?.home?.();});
on('clipEditNow','click',()=>{if(!studio.selected||studio.autoPending||studio.busy)return;studio.autoPending=true;uploadSource(studio.selected);});
on('clipPick', 'click', () => $('clipFile').click());
on('clipFile', 'change', (e) => { const f = e.target.files && e.target.files[0]; if(f){if(studio.oneClick){studio.selected=f;$('clipSelectedName').textContent=f.name;$('clipEditNow').disabled=false;}else uploadSource(f);} e.target.value = ''; });
on('clipRegen', 'click', regenerate);
/* Separate preview/export for non-destructive hard-cut timeline edits. */
let timelineDraft=null, timelineTicket=0;
function clearTimeline(){timelineDraft=null; ++timelineTicket; $('timelineRender').disabled=true; $('timelineResult').textContent=''; $('timelineOutput').replaceChildren();$('timelineSuggestions').replaceChildren();}
async function listTimelineAssets(){
  if(!studio.id||studio.busy)return;
  const id=studio.id;
  try{const reply=await api('/api/projects/'+id+'/timeline/assets');if(id!==studio.id)return;$('timelineAssetList').textContent=reply.assets.map(a=>`${a.id} (${a.duration.toFixed(2)}s${a.keywords?.length?' · '+a.keywords.join(', '):''})`).join(' · ');}
  catch(e){if(id===studio.id)$('timelineAssetList').textContent=e.message;}
}
async function previewTimeline(){
  if(!studio.id||studio.busy)return;clearTimeline();
  const id=studio.id,ticket=timelineTicket,instruction=$('timelineInstruction').value.trim();
  if(!instruction){$('timelineResult').textContent='Enter an editing instruction.';return;}
  $('timelinePreview').disabled=true;
  try{
    const result=await post('/api/projects/'+id+'/timeline/plan',{instruction,format:$('timelineFormat').value,editable_copy:$('timelineCopy').checked});
    if(id!==studio.id||ticket!==timelineTicket)return;
    timelineDraft={id,instruction,fingerprint:result.fingerprint,format:result.format,editable_copy:result.editable_copy};
    $('timelineResult').textContent=`${result.duration.toFixed(2)}s · ${result.frames} frames\n${result.changes.join('\n')}\n${result.warnings.join('\n')}${result.suggestions.length?'\nSuggestions (not applied):\n'+result.suggestions.map(s=>s.reason+(s.instruction?'\nTry: '+s.instruction:'')).join('\n'):''}`;
    $('timelineRender').disabled=false;
  }catch(e){if(id===studio.id&&ticket===timelineTicket)$('timelineResult').textContent=e.message;}
  finally{$('timelinePreview').disabled=false;}
}
async function exportTimeline(){
  if(studio.busy||!timelineDraft)return;
  const draft=timelineDraft;
  if(draft.id!==studio.id||draft.instruction!==$('timelineInstruction').value.trim()){clearTimeline();return;}
  studio.busy=true;$('timelineRender').disabled=true;$('timelineInstruction').disabled=true;$('timelinePreview').disabled=true;$('timelineFormat').disabled=true;$('timelineCopy').disabled=true;
  try{
    const {job_id}=await post('/api/projects/'+draft.id+'/timeline/render',{instruction:draft.instruction,fingerprint:draft.fingerprint,format:draft.format,editable_copy:draft.editable_copy});
    const job=await runJob(job_id,j=>{if(draft.id===studio.id)showStatus($('timelineResult'),j);});
    if(draft.id!==studio.id)return;
    const link=document.createElement('a');link.href=job.outputs.video;link.textContent='Download edited video';link.download='SkellyMotion-Timeline.mp4';
    const caps=document.createElement('a');caps.href=job.outputs.captions;caps.textContent='Download captions';caps.download='SkellyMotion-Timeline.vtt';
    $('timelineOutput').replaceChildren(link,document.createTextNode(' · '),caps);
    if(job.outputs.editable_project_id){const open=document.createElement('button');open.type='button';open.className='ghost-btn';open.textContent='Open editable copy';open.addEventListener('click',()=>openStudio(job.outputs.editable_project_id));$('timelineOutput').append(document.createTextNode(' '),open);}
    $('timelineResult').textContent='Export complete. Original recording unchanged.';
  }catch(e){if(draft.id===studio.id)$('timelineResult').textContent=e.message;}
  finally{studio.busy=false;$('timelineInstruction').disabled=false;$('timelinePreview').disabled=false;$('timelineFormat').disabled=false;$('timelineCopy').disabled=false;if(timelineDraft===draft)$('timelineRender').disabled=false;}
}
on('timelineInstruction','input',clearTimeline);
on('timelineAssets','click',listTimelineAssets);
on('timelinePreview','click',previewTimeline);
on('timelineRender','click',exportTimeline);

on('timelineFormat','change',clearTimeline);
on('timelineCopy','change',clearTimeline);
async function creativeTimeline(){
  if(!studio.id||studio.busy)return;
  clearTimeline();const id=studio.id,ticket=timelineTicket,base=$('timelineInstruction').value.trim();
  $('timelineCreative').disabled=true;$('timelineSuggestions').textContent='Finding alternatives…';
  try{const result=await post('/api/projects/'+id+'/timeline/creative',{instruction:base,goal:$('timelineGoal').value});
    if(id!==studio.id||ticket!==timelineTicket)return;
    const container=$('timelineSuggestions');container.textContent=result.warning;
    for(const hint of result.suggestions){const row=document.createElement('p');row.textContent=hint.reason+(hint.duration!==undefined?' · '+hint.duration.toFixed(2)+'s after edit':'');
      if(hint.instruction){const b=document.createElement('button');b.type='button';b.className='ghost-btn';b.textContent='Use suggestion';b.addEventListener('click',()=>{if(id!==studio.id||ticket!==timelineTicket)return;$('timelineInstruction').value=hint.instruction;clearTimeline();previewTimeline();});row.append(document.createTextNode(' '),b);}container.append(row);}
    if(!result.suggestions.length)container.append(document.createTextNode(' No supported suggestions found.'));
  }catch(e){if(id===studio.id&&ticket===timelineTicket)$('timelineSuggestions').textContent=e.message;}
  finally{$('timelineCreative').disabled=false;}
}
async function checkTimelineModels(){
  if(!studio.id||studio.busy)return;const id=studio.id;
  $('timelineModels').disabled=true;
  try{const status=await api('/api/projects/'+id+'/timeline/model-setup');if(id!==studio.id)return;
    const select=$('timelineModel');select.replaceChildren(new Option('No model',''),...status.models.map(m=>new Option(m,m)));
    $('timelineSetup').textContent=(status.connected?'Local service connected.':'Local service not detected.')+'\nProject drive free: '+(status.project_disk_free_bytes/1073741824).toFixed(1)+' GiB\n'+status.steps.join('\n')+'\n'+status.example_command+'\n'+status.warning;
  }catch(e){if(id===studio.id)$('timelineSetup').textContent=e.message;}finally{$('timelineModels').disabled=false;}
}
async function translateTimeline(){
  if(!studio.id||studio.busy)return;const id=studio.id,model=$('timelineModel').value,instruction=$('timelineInstruction').value.trim();
  if(!model||!instruction){$('timelineSetup').textContent='Select a detected model and enter a request.';return;}
  clearTimeline();const ticket=timelineTicket;$('timelineTranslate').disabled=true;
  try{const r=await post('/api/projects/'+id+'/timeline/creative',{model,instruction});if(id!==studio.id||ticket!==timelineTicket)return;
    $('timelineInstruction').value=r.proposal;$('timelineSetup').textContent=r.warning;await previewTimeline();
  }catch(e){if(id===studio.id&&ticket===timelineTicket)$('timelineSetup').textContent=e.message;}finally{$('timelineTranslate').disabled=false;}
}
on('timelineCreative','click',creativeTimeline);
on('timelineModels','click',checkTimelineModels);
on('timelineTranslate','click',translateTimeline);

/* Saved sequence studio. Never alter V2 preview or legacy Auto-edit. */
let seqState=null,seqAssets=[],seqEditId=null,seqEpoch=0,seqBusy=false,scenePanelController=null;
const cinematicHost={
 context:()=>seqState?{id:studio.id,revision:seqState.revision,epoch:seqEpoch,error:seqState.media_error,busy:seqBusy||studio.busy,assets:seqAssets,layers:seqState.state.layers}:null,
 post:(route,body)=>post('/api/projects/'+studio.id+'/sequence/'+route,body),
 job:runJob,
 showJob:(node,j)=>showStatus(node,j),
 prepare:(asset,seconds)=>{
   if(!seqState||seqBusy||studio.busy)throw Error('Sequence is busy.');
   const at=Math.round(seconds*30),length=Math.floor(asset.duration*30+1e-7);
   if(!Number.isFinite(seconds)||seconds<0||length<1||at+length>seqState.state.base.frames)throw Error('Take does not fit here; choose an earlier start or trim manually.');
   seqStopEdit();$('seqKind').value='visual';seqAssetChoices();$('seqAsset').value=asset.id;
   $('seqAt').value=at/30;$('seqLength').value=length/30;$('seqOffset').value=0;$('seqFade').value=0;$('seqFadeOut').value=0;
   $('seqPut').scrollIntoView({block:'center',behavior:'auto'});
 },
 setBusy:value=>{seqBusy=value;seqDraw();},
 reload:async()=>{seqBusy=false;await seqLoad();seqBusy=true;},
 url:route=>'/api/projects/'+studio.id+'/sequence/'+route
};
const cinematicLab=window.createSkellCinematicLab?.(cinematicHost);
const cinematicStage=window.attachSkellStage?.(cinematicHost);
const seqFrame=id=>Math.round(Number($(id).value)*30);
const seqSecs=n=>(n/30).toFixed(2);
function seqClear(){scenePanelController?.reset();seqTrackInvalidate();++seqEpoch;seqState=null;seqAssets=[];seqEditId=null;seqVocalClear();seqVocalCaption=null;$('seqVocalLyrics').value='';seqBasePreviewClear();$('seqPreviewAt').value='0';seqCompareClear();seqScoutClear();$('seqScoutQuery').value='';seqBlenderTemplates=[];seqComfyTemplates=[];seqBlenderClear();seqComfyClear();seqPortraitClear();seqEmblemClear();$('seqComfyPrompt').value='';$('seqComfySeed').value='0';seqNleClear();seqAnalogClear();seqStemReset();$('seqCaptionStyle').value='off';$('seqCaptionWords').value='';seqCaptionSync();seqBoard=null;seqBoardTab('refs');$('seqBoardBody').hidden=true;$('seqBoardImage').hidden=true;$('seqBoardImage').removeAttribute('src');$('seqBoardStatus').textContent='Load the production board.';$('seqPlanLyrics').value='';$('seqFxKeys').value='';cinematicLab?.reset();cinematicStage?.reset();$('seqCueResult').replaceChildren();for(const id of ['seqTracks','seqSuggestions','seqOutput','seqRipplePreview'])$(id).replaceChildren();$('seqStatus').textContent='Load the saved sequence.';seqDraw();}
const seqEvolutionLabels={violet_editorial:'Violet Editorial',nocturnal_ritual:'Nocturnal Ritual',liquid_chrome:'Liquid Chrome',liminal_echo:'Liminal Echo'};
function seqEditorialModeChange(){const mode=$('seqEditorialMode').value,evolution=Object.hasOwn(seqEvolutionLabels,mode);$('seqEditorialGhost').classList.toggle('hidden',mode!=='ghost'&&!evolution);$('seqEvolutionControls').classList.toggle('hidden',!evolution);$('seqGhostOnly').classList.toggle('hidden',evolution);$('seqEditorialDelay').disabled=evolution;$('seqEditorialDelayLabel').classList.toggle('hidden',evolution);}
function seqAssetChoices(){const kind=$('seqKind').value,old=$('seqAsset').value;const choices=['tracked','editorial','title'].includes(kind)?[]:kind==='sfx'?['pop','whoosh','riser','impact']:seqAssets.filter(a=>a.id!=='source'&&(kind==='visual'?a.has_video:a.has_audio)).map(a=>a.id);$('seqAsset').replaceChildren(...choices.map(k=>{const a=seqAssets.find(x=>x.id===k);return new Option(a?.rendered_scene?`Scene shot · ${(a.approved_range[1]/30).toFixed(2)}s · ${k.slice(-8)}`:a?.credit?`${a.credit.title} · ${a.approved_range[0]/30}–${a.approved_range[1]/30}s`:k,k)}));if(choices.includes(old))$('seqAsset').value=old;$('seqOffset').disabled=false;$('seqFade').disabled=kind==='sfx';$('seqFadeOut').disabled=kind==='sfx';$('seqGain').disabled=kind==='visual'||kind==='title';$('seqDuck').disabled=kind!=='music';$('seqTracking').classList.toggle('hidden',kind!=='tracked');$('seqEditorial').classList.toggle('hidden',kind!=='editorial');seqEditorialModeChange();$('seqAsset').disabled=['tracked','editorial','title'].includes(kind);$('seqCinematicCamera').classList.toggle('hidden',kind!=='visual');$('seqCinematicTitle').classList.toggle('hidden',kind!=='title');if(kind==='title')$('seqOffset').disabled=true;if(kind==='tracked'||kind==='editorial'){for(const id of ['seqOffset','seqFade','seqFadeOut','seqGain'])$(id).disabled=true;}else seqTrackInvalidate();if(kind!=='tracked')seqTrackInvalidate();}
function seqStopEdit(){seqTrackInvalidate();seqEditId=null;$('seqCamKeys').value='';$('seqFxKeys').value='';$('seqTitleText').value='';$('seqPut').textContent='Add layer';$('seqCancelEdit').classList.add('hidden');}
function seqLayerLabel(x){if(x.kind==='title')return x.title.text.split('\n')[0].slice(0,60);if(x.kind==='editorial')return seqEvolutionLabels[x.mode]||(x.mode==='ghost'?'Delayed ghost':'Moving photo collage');if(x.kind==='participant')return 'Live character';const a=seqAssets.find(v=>v.id===x.asset);return a?.rendered_scene?'Scene · '+x.asset.slice(-6):x.asset||x.effect||x.text||x.style;}
function seqDraw(){cinematicLab?.sync();cinematicStage?.sync();seqVocalSync();seqBasePreviewSync();seqCueChoices();seqBoardSync();seqStemSync();seqNleSync();seqAnalogSync();
 scenePanelController?.sync();scenePanelController?.ensure();
 const s=seqState,valid=!!s&&!s.media_error&&!seqBusy&&!studio.busy;for(const id of ['seqUndo','seqRedo','seqReset','seqRender','seqSetBase','seqPut','seqSuggest','seqFilm','seqSemantic','seqDocumentary','seqSetTransition'])$(id).disabled=!valid;
 $('seqUndo').disabled=!valid||!s?.can_undo;$('seqRedo').disabled=!valid||!s?.can_redo;$('seqReset').disabled=!s||seqBusy||studio.busy;$('seqTrackPreview').disabled=!valid||seqTrackFetching;
 if(!s)return;const state=s.state,total=state.base.frames,root=$('seqTracks');root.replaceChildren();
 $('seqStatus').textContent=s.media_error||`${seqSecs(total)}s · revision ${s.revision} · ${state.layers.length} independent clips${s.history_limited?' · older undo history trimmed to fit storage':''}`;
 function track(name,items,color){const row=document.createElement('div');row.style.cssText='display:grid;grid-template-columns:70px minmax(0,1fr);align-items:center;gap:6px';const label=document.createElement('strong');label.textContent=name;const rail=document.createElement('div');rail.style.cssText='position:relative;height:30px;background:#22252c;border:1px solid #454955;border-radius:4px;overflow:hidden';for(const item of items){const block=document.createElement('button');block.type='button';block.textContent=item.label;block.title=item.label+' · '+seqSecs(item.at)+'s';block.style.cssText=`position:absolute;top:2px;bottom:2px;left:${100*item.at/total}%;width:${100*item.length/total}%;border:1px solid #777;border-radius:3px;background:${color};color:#fff;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;font-size:11px;padding:1px;`;if(item.layer&&valid)block.addEventListener('click',()=>seqEditLayer(item.layer));else if(name==='Base'&&valid)block.addEventListener('click',()=>{$('seqBasePreviewPanel').open=true;$('seqPreviewAt').value=String(item.at);seqBasePreviewSync();seqBasePreview();});else block.disabled=true;rail.append(block);}row.append(label,rail);root.append(row);}
 let cursor=0;track('Base',state.base.pieces.map(p=>{const a={at:cursor,length:p.length,label:p.asset};cursor+=p.length;return a;}),'#3d4758');
 // Overlapping cutaways remain individually accessible in the list below.
 for(const [kind,label,col] of [['visual','Picture','#45446f'],['tracked','Tracking','#3a666f'],['music','Music','#315a50'],['stem','Stems','#426a53'],['title','Titles','#8b7045'],['sfx','SFX','#795138']])track(label,state.layers.filter(x=>x.kind===kind).map(x=>({at:x.at,length:x.length,label:seqLayerLabel(x),layer:x})),col);
 if(state.analog_ritual)track('Optical',state.analog_ritual.events.map(e=>({at:e.at,length:e.length,label:e.kind})),'#83724d');
 if(state.layers.some(x=>x.kind==='editorial'))track('Editorial',state.layers.filter(x=>x.kind==='editorial').map(x=>({at:x.at,length:x.length,label:seqLayerLabel(x),layer:x})),'#62533b');
 if(state.layers.some(x=>x.kind==='participant'))track('Character',state.layers.filter(x=>x.kind==='participant').map(x=>({at:x.at,length:x.length,label:seqLayerLabel(x),layer:x})),'#665075');
 for(const x of state.layers){const row=document.createElement('div');row.className='preset-bar';const name=document.createElement('span');name.textContent=`${x.kind} · ${seqLayerLabel(x)} · ${seqSecs(x.at)}–${seqSecs(x.at+x.length)}s`;const e=document.createElement('button');e.type='button';e.className='ghost-btn';e.textContent='Edit';e.disabled=!valid;e.onclick=()=>seqEditLayer(x);const d=document.createElement('button');d.type='button';d.className='ghost-btn';d.textContent='Remove';d.disabled=!valid;d.onclick=()=>seqMutate({op:'remove',id:x.id});row.append(name,e,d);root.append(row);}
 cursor=0;const cut=$('seqCut'),old=cut.value;cut.replaceChildren(...state.base.pieces.slice(0,-1).map(p=>{cursor+=p.length;const t=state.transitions.find(x=>x.at===cursor);return new Option(seqSecs(cursor)+'s · '+(t?'dip '+seqSecs(t.half*2)+'s':'cut'),String(cursor));}));if([...cut.options].some(o=>o.value===old))cut.value=old;$('seqSetTransition').disabled=!valid||!cut.options.length;seqCutChange();
}
function seqCutChange(){const t=seqState?.state.transitions.find(x=>x.at===Number($('seqCut').value));$('seqTransition').value=t?'dip':'cut';$('seqHalf').value=t?t.half/30:.2;}
function seqEditLayer(x){if(seqBusy||!seqState)return;if(x.kind==='participant'){seqStopEdit();scenePanelController?.editLive(x,seqState.revision);return;}seqEditId=x.id;$('seqCamKeys').value=x.camera?JSON.stringify(x.camera):'';$('seqFxKeys').value=x.effects?JSON.stringify(x.effects):'';if(x.kind==='title'){for(const [key,id] of Object.entries({text:'seqTitleText',x:'seqTitleX',y:'seqTitleY',size:'seqTitleSize',color:'seqTitleColor',style:'seqTitleStyle'}))$(id).value=x.title[key];}$('seqKind').value=x.kind;seqAssetChoices();$('seqAsset').value=x.asset||x.effect||'';if(x.kind==='editorial'){$('seqEditorialMode').value=x.mode;$('seqEvolutionStrength').value=String(x.strength??.75);$('seqEvolutionHeading').value=x.heading??'';$('seqEvolutionSeed').value=x.seed??59;$('seqEvolutionSubject').checked=x.subject??true;$('seqEditorialDelay').value=x.delay_frames;$('seqEditorialShift').value=x.shift??.2;$('seqEditorialOpacity').value=x.opacity??.4;$('seqEditorialPulse').checked=x.pulse??false;$('seqEditorialRefine').checked=x.refine_matte??true;['seqEditorialX','seqEditorialY','seqEditorialW','seqEditorialH'].forEach((id,i)=>$(id).value=(x.region||[.2,.2,.4,.6])[i]);seqEditorialModeChange();}$('seqAt').value=x.at/30;$('seqLength').value=x.length/30;$('seqOffset').value=(x.offset||0)/30;$('seqFade').value=(x.fade_in??x.fade??0)/30;$('seqFadeOut').value=(x.fade_out??x.fade??0)/30;$('seqGain').value=x.gain??.15;$('seqDuck').checked=x.duck??true;if(x.kind==='tracked'){['seqTrackX','seqTrackY','seqTrackW','seqTrackH'].forEach((id,i)=>$(id).value=x.region[i]);$('seqTrackStyle').value=x.style;$('seqTrackMode').value=x.mode;seqSceneHint();$('seqTrackText').value=x.text;if(seqTrackAspect()!==x.aspect)$('seqFormat').value=x.aspect==='landscape'?'720p':x.aspect;seqTrackInvalidate();}$('seqPut').textContent='Update layer';$('seqCancelEdit').classList.remove('hidden');}
async function seqLoad(){if(!studio.id||seqBusy||studio.busy)return;const id=studio.id,t=++seqEpoch;seqBusy=true;seqDraw();let loadError='';try{const r=await api('/api/projects/'+id+'/sequence');if(id!==studio.id||t!==seqEpoch)return;seqState=r;seqAssets=r.assets;seqBlenderTemplates=r.blender_templates||[];seqComfyTemplates=r.comfy_templates||[];cinematicLab?.setAvailable(r.scene_renderer_available);cinematicStage?.setAvailable(r.stage_renderer_available);$('seqCueResult').replaceChildren();seqStopEdit();seqAssetChoices();$('seqSuggestions').replaceChildren();}catch(e){if(t===seqEpoch){loadError=e.message||String(e);seqState=null;seqAssets=[];$('seqTracks').replaceChildren();}}finally{seqBusy=false;if(t===seqEpoch){seqDraw();if(loadError)$('seqStatus').textContent=loadError;}}}
async function seqStageShot(clip){
 const id=studio.id;if(!id||studio.busy||seqBusy)throw Error('Sequence is busy. Try again.');
 await seqLoad();
 if(id!==studio.id||seqBusy||!seqState||seqState.media_error)throw Error('Could not load the saved sequence.');
 const a=seqAssets.find(x=>x.id===clip.asset&&x.rendered_scene);
 if(!a||a.approved_range[1]!==clip.frames)throw Error('Rendered clip is unavailable or changed.');
 seqStopEdit();$('seqKind').value='visual';seqAssetChoices();$('seqAsset').value=a.id;
 $('seqLength').value=clip.frames/30;$('seqOffset').value=0;$('seqFade').value=0;$('seqFadeOut').value=0;
 $('seqStatus').textContent='Scene clip selected · choose timeline start, then Add layer. Original audio stays.';
 $('seqPut').scrollIntoView({block:'nearest'});$('seqPut').focus({preventScroll:true});
}
async function seqStageLive(scene,editing){
 if(!seqState||seqBusy||studio.busy||seqState.media_error)throw Error('Load a valid saved sequence first.');
 const id=studio.id,t=seqEpoch,revision=seqState.revision;
 if(editing&&editing.revision!==revision)throw Error('Sequence changed; select the live layer again before editing.');
 const start=Math.round(scene.start*30),length=scene.frames*5/4;
 if(!Number.isFinite(scene.start)||Math.abs(scene.start*30-start)>1e-5||!Number.isInteger(length)||scene.frames<8||scene.frames>288||scene.frames%4||(scene.columns*scene.rows>1&&scene.frames>120))throw Error('Use a 30 fps-aligned source time and 8–288 frames, divisible by four (atlas up to 120).');
 let cursor=0;const matches=[];
 for(const p of seqState.state.base.pieces){if(p.asset==='source'&&start>=p.start&&start+length<=p.start+p.length)matches.push(cursor+start-p.start);cursor+=p.length;}
 if(matches.length!==1)throw Error('Live placement requires one intact, unambiguous original source interval.');
 const key=editing?.id||'live-'+crypto.randomUUID().replaceAll('-','').slice(0,24);
 if(editing&&!seqState.state.layers.some(x=>x.id===key&&x.kind==='participant'))throw Error('Live layer no longer exists.');
 seqBusy=true;seqDraw();
 try{
   const r=await post('/api/projects/'+id+'/sequence/edit',{revision,action:{op:'put',layer:{id:key,kind:'participant',at:matches[0],length,scene}}});
   if(id!==studio.id||t!==seqEpoch)throw Error('Project changed.');
   seqState=r;seqStopEdit();$('seqSuggestions').replaceChildren();$('seqOutput').replaceChildren();$('seqRipplePreview').replaceChildren();
   return {id:key,revision:r.revision};
 }finally{seqBusy=false;if(t===seqEpoch)seqDraw();}
}
async function seqMutate(action){if(!seqState||seqBusy||studio.busy)return;const id=studio.id,t=seqEpoch;seqBusy=true;seqDraw();let err='';try{const r=await post('/api/projects/'+id+'/sequence/edit',{revision:seqState.revision,action});if(id!==studio.id||t!==seqEpoch)return;seqState=r;seqStopEdit();$('seqSuggestions').replaceChildren();$('seqOutput').replaceChildren();$('seqRipplePreview').replaceChildren();}catch(e){err=e.message;}finally{seqBusy=false;if(t===seqEpoch){seqDraw();if(err)$('seqStatus').textContent=err;}}}
async function seqSuggest(mode='direct'){if(!seqState||seqBusy||studio.busy)return;const id=studio.id,t=seqEpoch,revision=seqState.revision;seqBusy=true;seqDraw();$('seqSuggestions').textContent='Analyzing bounded samples…';try{const r=await post('/api/projects/'+id+'/sequence/creative',{revision,instruction:$('seqIntent').value,model:mode==='direct'?$('seqModel').value:'',mode});if(id!==studio.id||t!==seqEpoch||seqState.revision!==revision)return;const root=$('seqSuggestions');root.textContent=r.warning;for(const hint of r.suggestions){const line=document.createElement('p');line.textContent=hint.reason;if(hint.preview){const summary=document.createElement('p');summary.textContent=`Proposed: ${seqSecs(hint.preview.before_frames)}s → ${seqSecs(hint.preview.after_frames)}s · ${hint.preview.layers.length} clips · ${hint.preview.transitions.length} transitions`;line.append(summary);for(const a of hint.action.actions||[]){const entry=document.createElement('div');entry.textContent=a.op==='ripple'?a.instruction:a.op==='put'?`${a.layer.kind}: ${a.layer.asset||a.layer.effect} at ${seqSecs(a.layer.at)}s for ${seqSecs(a.layer.length)}s`:`${a.kind} at ${seqSecs(a.at)}s`;line.append(entry);}}for(const e of hint.evidence||[]){const proof=document.createElement('div');proof.textContent=e.cue?`${e.asset} · ${e.at_seconds.toFixed(2)}s · ${e.cue} · relative margin ${e.competitor_margin}`:`${e.asset} · ${e.at_seconds.toFixed(2)}s`;line.append(proof);if(e.credit){const cr=document.createElement('div');cr.textContent=`${e.credit.title} · ${e.credit.creator} · ${e.credit.license} · ${e.credit.context}`;line.append(cr);}}if(hint.action){const b=document.createElement('button');b.type='button';b.className='ghost-btn';b.textContent='Apply';b.onclick=()=>{if(t===seqEpoch&&seqState?.revision===revision)seqMutate(hint.action);};line.append(document.createTextNode(' '),b);}root.append(line);}if(!r.suggestions.length)root.append(document.createTextNode(' No supported suggestions. Add footage or a local music asset.'));}catch(e){if(t===seqEpoch)$('seqSuggestions').textContent=e.message;}finally{seqBusy=false;if(t===seqEpoch)seqDraw();}}
async function seqRender(){if(!seqState||seqBusy||studio.busy)return;const caption_style=$('seqCaptionStyle').value;let caption_words=[];try{if(caption_style!=='off'&&$('seqCaptionWords').value.trim()){caption_words=JSON.parse($('seqCaptionWords').value);if(!Array.isArray(caption_words)||!caption_words.length)throw Error('Supply an array of timed words');}}catch(e){$('seqStatus').textContent='Invalid authored word timings: '+e.message;return;}const id=studio.id,t=seqEpoch;seqBusy=true;studio.busy=true;seqDraw();let err='';try{const r=await post('/api/projects/'+id+'/sequence/render',{revision:seqState.revision,format:$('seqFormat').value,encoder:$('seqEncoder').value,review_picture:!!$('seqReviewPicture')?.checked,deep_review:!!$('seqDeepReview')?.checked,caption_style,caption_words});const job=await runJob(r.job_id,j=>{if(t===seqEpoch)showStatus($('seqStatus'),j);});if(t!==seqEpoch||id!==studio.id)return;const root=$('seqOutput');root.replaceChildren();const heading=document.createElement('strong');heading.textContent='Rendered sequence · revision '+job.outputs.revision;root.append(heading);if(job.outputs.review){const p=document.createElement('p');p.textContent=`Export check: ${job.outputs.review.frames} frames · A/V delta ${job.outputs.review.av_delta_ms} ms${job.outputs.review.presentation_clock_verified?' · packet clock verified':''}`;root.append(p);}if(job.outputs.headroom){const r=job.outputs.headroom;const p=document.createElement('p');p.textContent=`Audio delivery: ${r.after_dbtp??'silent'} dBTP${r.attenuation_db?' · '+r.attenuation_db.toFixed(2)+' dB safety attenuation':' · no safety attenuation'}`;root.append(p);}if(job.outputs.deep_review){const r=job.outputs.deep_review;const p=document.createElement('p');p.textContent=`Full decode: ${r.decoded_frames} frames · ${r.integrated_lufs??'below measurement floor'} LUFS · ${r.true_peak_dbtp??'silent'} dBTP`;root.append(p);for(const warning of r.warnings||[]){const w=document.createElement('p');w.textContent=warning;root.append(w);}}if(job.outputs.visual_review){const review=job.outputs.visual_review;const p=document.createElement('p');p.textContent=`Decoded picture review: ${review.counts.consistent} consistent samples · ${review.needs_review?'review flagged samples':'no sampled mismatches'}`;root.append(p);}if(job.outputs.tracking?.length){for(const t of job.outputs.tracking){const p=document.createElement('p');p.textContent='Tracked '+t.mode+' · '+t.frames+' frames · confidence '+Math.round(t.min_confidence*100)+'% · max reprojection '+t.max_error_px.toFixed(2)+' px';root.append(p);}}if(job.outputs.participants?.length){for(const t of job.outputs.participants){const p=document.createElement('p');p.textContent='Live character · '+t.frames+' frames · '+(t.shots?.some(s=>s.stationary_surface)?'stationary-surface depth':'fresh depth composition');root.append(p);}}if(job.outputs.encoder){const info=document.createElement('p');info.textContent=`Encoder: ${job.outputs.encoder}${job.outputs.fallback?' · '+job.outputs.fallback:''}`;root.append(info);}if(job.outputs.video){const video=document.createElement('video');video.controls=true;video.playsInline=true;video.preload='metadata';video.src=job.outputs.video;video.className='sequence-export-preview';root.append(video);}const links=document.createElement('div');links.className='sequence-export-links';for(const [key,label] of [['video','Download sequence'],['captions','Download captions'],['styled_captions','Download styled ASS'],['credits','Download footage credits']]){if(!job.outputs[key])continue;const a=document.createElement('a');a.href=job.outputs[key];a.textContent=label;a.download='';links.append(a);}root.append(links);}catch(e){err=e.message;}finally{studio.busy=false;seqBusy=false;if(t===seqEpoch){seqDraw();if(err)$('seqStatus').textContent=err;}}}
async function seqUploadFootage(){if(!studio.id||studio.busy||seqBusy)return;const file=$('seqFootageFile').files[0];if(!file){$('seqStatus').textContent='Choose a footage video.';return;}const id=studio.id,t=seqEpoch,form=new FormData();const meta={title:$('seqFootageTitle').value.trim(),creator:$('seqFootageCreator').value.trim(),license:$('seqFootageLicense').value,source_url:$('seqFootageUrl').value.trim(),keywords:$('seqFootageTags').value.split(',').map(s=>s.trim()).filter(Boolean),context:$('seqFootageContext').value.trim(),start:Number($('seqFootageIn').value),end:Number($('seqFootageOut').value),confirmed:$('seqFootageConfirm').checked};form.append('file',file);form.append('metadata',JSON.stringify(meta));seqBusy=true;seqDraw();try{await api('/api/projects/'+id+'/sequence/footage',{method:'POST',body:form});if(id!==studio.id||t!==seqEpoch)return;$('seqFootageFile').value='';$('seqFootageConfirm').checked=false;seqBusy=false;await seqLoad();}catch(e){if(t===seqEpoch)$('seqStatus').textContent=e.message;}finally{seqBusy=false;if(t===seqEpoch){const message=$('seqStatus').textContent;seqDraw();$('seqStatus').textContent=message;}}}
async function seqUploadMusic(){if(!studio.id||studio.busy||seqBusy)return;const file=$('seqMusicFile').files[0];if(!file){$('seqStatus').textContent='Choose an audio file.';return;}const id=studio.id,t=seqEpoch,form=new FormData();form.append('file',file);seqBusy=true;seqDraw();try{await api('/api/projects/'+id+'/sequence/music',{method:'POST',body:form});if(id!==studio.id||t!==seqEpoch)return;$('seqMusicFile').value='';seqBusy=false;await seqLoad();}catch(e){if(t===seqEpoch)$('seqStatus').textContent=e.message;}finally{seqBusy=false;if(t===seqEpoch){const message=$('seqStatus').textContent;seqDraw();$('seqStatus').textContent=message;}}}
async function seqPreviewRipple(){if(!seqState||seqBusy||studio.busy)return;const id=studio.id,t=seqEpoch,revision=seqState.revision,instruction=$('seqBase').value.trim(),root=$('seqRipplePreview');root.replaceChildren();if(!instruction){root.textContent='Enter cut, insert or replace.';return;}seqBusy=true;seqDraw();try{const action={op:'ripple',instruction};const r=await post('/api/projects/'+id+'/sequence/preview-edit',{revision,action});if(id!==studio.id||t!==seqEpoch||seqState?.revision!==revision)return;const summary=document.createElement('p');summary.textContent=`Duration: ${seqSecs(seqState.state.base.frames)}s → ${seqSecs(r.state.base.frames)}s`;root.append(summary);for(const text of [...r.state.base.changes,...(r.state.ripple_report||[])]){const p=document.createElement('div');p.textContent=text;root.append(p);}const apply=document.createElement('button');apply.type='button';apply.className='ghost-btn';apply.textContent='Apply reviewed ripple edit';apply.onclick=()=>{if(t===seqEpoch&&id===studio.id&&seqState?.revision===revision&&$('seqBase').value.trim()===instruction)seqMutate(action);else root.textContent='Edit changed; preview again.';};root.append(apply);}catch(e){if(t===seqEpoch)root.textContent=e.message;}finally{seqBusy=false;if(t===seqEpoch)seqDraw();}}
async function seqDetectModels(){const select=$('seqModel'),previous=select.value,status=$('seqModelStatus');try{const r=await api('/api/creator/writing-models');select.replaceChildren(new Option('Direct analysis (no model)',''),...(r.models||[]).map(m=>new Option(m.name,m.name)));if([...select.options].some(o=>o.value===previous))select.value=previous;status.textContent=r.connected?(r.models.length?'Local models detected. Proposals are validated before review.':'Ollama connected; no models installed.'):'Ollama is not connected. Direct analysis remains available.';}catch(e){status.textContent='Model detection unavailable. Direct analysis remains available.';}}
let seqTrackPreviewEpoch=0,seqTrackDrag=null,seqTrackLoaded=null,seqTrackFetching=false;
const seqTrackIds=['seqTrackX','seqTrackY','seqTrackW','seqTrackH'];
function seqTrackAspect(){const f=$('seqFormat').value;return ['720p','1080p','2160p'].includes(f)?'landscape':f;}
function seqTrackInvalidate(){++seqTrackPreviewEpoch;seqTrackDrag=null;seqTrackLoaded=null;$('seqTrackFrame').classList.add('hidden');$('seqTrackCandidates').replaceChildren();$('seqTrackImage').removeAttribute('src');$('seqTrackPreviewStatus').textContent='Load the first frame, then drag around the surface to follow.';}
function seqTrackPaint(){const values=seqTrackIds.map(id=>Number($(id).value));if(values.some(v=>!Number.isFinite(v)))return;const [x,y,w,h]=values;Object.assign($('seqTrackBox').style,{left:(100*x)+'%',top:(100*y)+'%',width:(100*w)+'%',height:(100*h)+'%'});}
async function seqTrackPreview(){
 if(!seqState||seqBusy||studio.busy||seqTrackFetching||$('seqKind').value!=='tracked')return;
 const at=seqFrame('seqAt'),revision=seqState.revision,id=studio.id,format=$('seqFormat').value,discover=$('seqTrackDiscover').value,length=discover==='manual'?30:seqFrame('seqLength');
 seqTrackInvalidate();const epoch=seqTrackPreviewEpoch;seqTrackFetching=true;$('seqTrackPreview').disabled=true;$('seqTrackPreviewStatus').textContent=discover==='manual'?'Decoding the selected frame…':'Finding and testing candidate regions…';
 try{
  const data=await post('/api/projects/'+id+'/sequence/tracking-frame',{revision,at,format:format==='2160p'?'1080p':format,discover,length});
  if(epoch!==seqTrackPreviewEpoch||studio.id!==id||seqState?.revision!==revision||seqFrame('seqAt')!==at||$('seqFormat').value!==format)return;
  const img=$('seqTrackImage');
  img.onload=()=>{if(epoch!==seqTrackPreviewEpoch)return;seqTrackLoaded={revision,at,format};$('seqTrackFrame').classList.remove('hidden');seqTrackPaint();seqTrackShowCandidates(data.candidates||[],discover,data.discovery_message||'');};
  img.onerror=()=>{if(epoch===seqTrackPreviewEpoch)$('seqTrackPreviewStatus').textContent='Could not display the reference frame.';};
  img.src='data:image/jpeg;base64,'+data.image;
 }catch(e){if(epoch===seqTrackPreviewEpoch)$('seqTrackPreviewStatus').textContent=e.message;}finally{seqTrackFetching=false;$('seqTrackPreview').disabled=!seqState||!!seqState.media_error||seqBusy;}
}
function seqTrackShowCandidates(candidates,kind,message){
 const root=$('seqTrackCandidates');root.replaceChildren();const status=$('seqTrackPreviewStatus');
 if(kind==='manual'){status.textContent='Drag around the surface (minimum 10% of each dimension).';return;}
 if(!candidates.length){status.textContent=(message||'No reliable region proposed.')+' Try another frame or select manually.';return;}
 function apply(c,b){if(!seqTrackLoaded)return;for(const button of root.querySelectorAll('button'))button.setAttribute('aria-pressed',String(button===b));seqTrackIds.forEach((id,j)=>$(id).value=c.region[j]);$('seqTrackMode').value=kind==='surface'?'perspective':kind==='pose'||kind==='hand'?kind:'similarity';seqSceneHint();seqTrackPaint();status.textContent=c.label+' · '+c.features+' features · '+(c.checked_frames/30).toFixed(1)+'s checked. Review the box, then Add layer.';}
 for(const [i,c] of candidates.entries()){const b=document.createElement('button');b.type='button';b.className='ghost-btn';b.textContent=(kind==='surface'?'Surface':kind==='moving'?'Motion':kind==='hand'?'Hand':kind==='pose'?'Body':c.label.startsWith('Head')?'Head':'Person')+' '+(i+1);b.title=c.label+' · '+c.features+' features · '+c.checked_frames+' checked frames';b.setAttribute('aria-pressed','false');b.onclick=()=>apply(c,b);root.append(b);}
 apply(candidates[0],root.firstElementChild);
}
function seqTrackPoint(e){const r=$('seqTrackFrame').getBoundingClientRect();return [Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))];}
function seqTrackResize(e){
 if(!seqTrackDrag||seqTrackDrag.pointer!==e.pointerId)return;
 for(const b of $('seqTrackCandidates').querySelectorAll('button'))b.setAttribute('aria-pressed','false');
 const [x,y]=seqTrackPoint(e),[sx,sy]=seqTrackDrag.start;
 const values=[Math.min(x,sx),Math.min(y,sy),Math.abs(x-sx),Math.abs(y-sy)];
 seqTrackIds.forEach((id,i)=>$(id).value=values[i].toFixed(4));seqTrackPaint();
}
$('seqTrackFrame').addEventListener('pointerdown',e=>{if(!seqTrackLoaded||e.button!==0)return;e.preventDefault();seqTrackDrag={pointer:e.pointerId,start:seqTrackPoint(e),previous:seqTrackIds.map(id=>$(id).value)};$('seqTrackFrame').setPointerCapture(e.pointerId);});
$('seqTrackFrame').addEventListener('pointermove',seqTrackResize);
function seqTrackFinish(e,cancelled){if(!seqTrackDrag||seqTrackDrag.pointer!==e.pointerId)return;if(!cancelled)seqTrackResize(e);const w=Number($('seqTrackW').value),h=Number($('seqTrackH').value);if(cancelled||w<.10||h<.10){seqTrackIds.forEach((id,i)=>$(id).value=seqTrackDrag.previous[i]);$('seqTrackPreviewStatus').textContent='Choose a larger rectangle (at least 10% wide and high).';}seqTrackDrag=null;seqTrackPaint();}
$('seqTrackFrame').addEventListener('pointerup',e=>seqTrackFinish(e,false));$('seqTrackFrame').addEventListener('pointercancel',e=>seqTrackFinish(e,true));
seqTrackIds.forEach(id=>on(id,'input',()=>{for(const b of $('seqTrackCandidates').querySelectorAll('button'))b.setAttribute('aria-pressed','false');seqTrackPaint();}));on('seqAt','input',seqTrackInvalidate);on('seqLength','input',seqTrackInvalidate);on('seqFormat','change',seqTrackInvalidate);on('seqTrackDiscover','change',()=>{seqTrackInvalidate();$('seqTrackPreview').textContent=$('seqTrackDiscover').value==='manual'?'Load shot frame':'Find regions';});on('seqTrackPreview','click',seqTrackPreview);
function seqSceneHint(){$('seqSceneHint').classList.toggle('hidden',!['scene','lettering'].includes($('seqTrackStyle').value));$('seqModelHint').classList.toggle('hidden',!(['pose','hand'].includes($('seqTrackMode').value)||['pose','hand'].includes($('seqTrackDiscover').value)||['behind','subject'].includes($('seqTrackStyle').value)));$('seqSubjectHint').classList.toggle('hidden',$('seqTrackStyle').value!=='subject');}
on('seqTrackMode','change',seqSceneHint);on('seqTrackDiscover','change',seqSceneHint);
on('seqTrackStyle','change',()=>{if($('seqTrackStyle').value==='subject')$('seqTrackMode').value='pose';if($('seqTrackStyle').value==='lettering'&&!['similarity','perspective'].includes($('seqTrackMode').value))$('seqTrackMode').value='perspective';seqSceneHint();});
on('seqModelRefresh','click',seqDetectModels);
let seqVocalResult=null,seqVocalCaption=null;
function seqVocalKey(){return JSON.stringify([studio.id,seqEpoch,seqState?.revision,$('seqVocalLayer').value,$('seqVocalLyrics').value]);}
function seqVocalCurrent(){return !!seqVocalResult&&seqVocalResult.key===seqVocalKey()&&!!seqState&&!seqState.media_error;}
function seqVocalClear(){seqVocalResult=null;$('seqVocalStatus').textContent='';$('seqVocalTranscript').textContent='';$('seqVocalTranscript').hidden=true;$('seqPlanUseVocal').checked=false;}
function seqVocalLyricsForPlan(){const r=seqVocalResult?.data,track=seqState?.state.layers.find(x=>x.id===$('seqCueTrack').value);return seqVocalCurrent()&&r.matched&&track?.at===r.timeline_start&&track?.length===r.frames&&!$('seqPlanLyrics').value.trim()?r.lyrics:[];}
function seqVocalPlanKey(){return JSON.stringify($('seqPlanUseVocal').checked?seqVocalLyricsForPlan():[]);}
function seqVocalSync(){
 const valid=!!seqState&&!seqState.media_error&&!seqBusy&&!studio.busy,rows=seqState?.state.layers.filter(x=>['music','stem'].includes(x.kind)&&x.gain>0&&x.length>=30&&x.length<=18000)||[];
 seqStemOptions($('seqVocalLayer'),rows.map(x=>[x.id,x.asset+' · '+seqSecs(x.at)+'s']),'Choose audio layer');
 if(seqVocalResult&&!seqVocalCurrent())seqVocalClear();
 if(seqVocalCaption&&(seqVocalCaption.revision!==seqState?.revision||seqVocalCaption.epoch!==seqEpoch)){
  if($('seqCaptionWords').value===seqVocalCaption.text){$('seqCaptionWords').value='';$('seqVocalStatus').textContent='Timeline changed; copied vocal timings cleared. Review again.';}
  seqVocalCaption=null;
 }
 $('seqVocalLayer').disabled=!valid||!rows.length;$('seqVocalLyrics').disabled=!valid;
 $('seqVocalRun').disabled=!valid||!seqState?.vocal_review_available||!$('seqVocalLayer').value;
 const data=seqVocalResult?.data;
 $('seqVocalCaptions').disabled=!valid||!seqVocalCurrent()||!data?.words.length;
 $('seqVocalPlan').disabled=!valid||!seqVocalCurrent()||!data?.lyrics.length;
 if(valid&&!seqState?.vocal_review_available)$('seqVocalStatus').textContent='Local speech recognizer not configured.';
}
async function seqVocalRun(){
 if($('seqVocalRun').disabled)return;
 const key=seqVocalKey(),id=studio.id,epoch=seqEpoch,revision=seqState.revision,music_layer=$('seqVocalLayer').value,lyrics=$('seqVocalLyrics').value,root=$('seqVocalStatus');
 seqVocalClear();seqBusy=true;studio.busy=true;seqDraw();root.textContent='Recognizing the selected audio excerpt…';
 try{const r=await post('/api/projects/'+id+'/sequence/vocal-review',{revision,music_layer,lyrics});
 const job=await runJob(r.job_id,j=>{if(id===studio.id&&epoch===seqEpoch)showStatus(root,j);});
 if(key!==seqVocalKey())return;
 const data=job.outputs;seqVocalResult={key,data};root.textContent=(data.matched?'Matched authored lyrics':data.authored?'Lyrics did not match; no timings assigned':'Recognized draft')+' · '+data.recognized_count+' words · '+data.low_confidence+' weak/missing confidence';
 $('seqVocalTranscript').textContent=data.recognized_text;$('seqVocalTranscript').hidden=false;
 }catch(e){if(id===studio.id&&epoch===seqEpoch)root.textContent=e.message||String(e);}finally{seqBusy=false;studio.busy=false;if(id===studio.id&&epoch===seqEpoch)seqDraw();}
}
on('seqVocalRun','click',seqVocalRun);on('seqVocalLayer','change',()=>{seqVocalClear();seqDraw();});on('seqVocalLyrics','input',()=>{seqVocalClear();seqVocalSync();seqCueChoices();});
on('seqVocalCaptions','click',()=>{if(!seqVocalCurrent()||$('seqVocalCaptions').disabled)return;const text=JSON.stringify(seqVocalResult.data.words,null,2);if($('seqCaptionWords').value&&$('seqCaptionWords').value!==text&&!confirm('Replace existing authored caption timings?'))return;$('seqCaptionWords').value=text;if($('seqCaptionStyle').value==='off')$('seqCaptionStyle').value='word-highlight';seqVocalCaption={revision:seqState.revision,epoch:seqEpoch,text};$('seqCaptionStyle').closest('details').open=true;seqCaptionSync();});
on('seqVocalPlan','click',()=>{if(!seqVocalCurrent()||$('seqVocalPlan').disabled)return;if($('seqPlanLyrics').value.trim()){$('seqVocalStatus').textContent='Clear imported LRC before using reviewed lyric ranges.';return;}$('seqCueTrack').value=seqVocalResult.data.layer;$('seqPlanUseVocal').checked=true;$('seqCuePanel').open=true;seqPlanClear();seqDraw();});
let seqPreviewKey='',seqPreviewFetching=false,seqPreviewRequestKey='';
function seqBaseKey(){return JSON.stringify([studio.id,seqEpoch,seqState?.revision,$('seqFormat').value,$('seqPreviewAt').value]);}
function seqBasePreviewClear(){seqPreviewKey='';$('seqPreviewImage').hidden=true;$('seqPreviewImage').removeAttribute('src');$('seqPreviewStatus').textContent='';}
function seqBasePreviewSync(){
 const slider=$('seqPreviewAt'),valid=!!seqState&&!seqState.media_error&&!seqBusy&&!studio.busy;
 slider.max=Math.max(0,(seqState?.state.base.frames||1)-1);slider.disabled=!valid;
 $('seqPreviewTime').textContent=seqSecs(Number(slider.value))+'s';$('seqPreviewLoad').disabled=!valid||seqPreviewFetching;
 if(seqPreviewKey&&seqPreviewKey!==seqBaseKey())seqBasePreviewClear();
 if(seqPreviewFetching&&seqPreviewRequestKey!==seqBaseKey())$('seqPreviewStatus').textContent='Finishing previous preview…';
}
async function seqBasePreview(){
 if(!seqState||$('seqPreviewLoad').disabled)return;
 const key=seqBaseKey(),id=studio.id,revision=seqState.revision,at=Number($('seqPreviewAt').value),format=$('seqFormat').value,root=$('seqPreviewStatus');
 seqBasePreviewClear();seqPreviewFetching=true;seqPreviewRequestKey=key;seqBasePreviewSync();root.textContent='Decoding base picture…';
 try{const r=await post('/api/projects/'+id+'/sequence/base-preview',{revision,at,format});if(key!==seqBaseKey())return;seqPreviewKey=key;$('seqPreviewImage').src=r.image;$('seqPreviewImage').hidden=false;root.textContent=r.asset+' · source '+seqSecs(r.source_frame)+'s';}
 catch(e){if(key===seqBaseKey())root.textContent=e.message||String(e);}finally{seqPreviewFetching=false;seqPreviewRequestKey='';if(key!==seqBaseKey())seqBasePreviewClear();seqBasePreviewSync();}
}
on('seqPreviewAt','input',()=>{seqBasePreviewClear();seqBasePreviewSync();});on('seqPreviewLoad','click',seqBasePreview);on('seqFormat','change',seqBasePreviewSync);
let seqProductionPlan=null;
function seqPlanClear(){seqProductionPlan=null;$('seqPlanResult').replaceChildren();$('seqPlanSave').disabled=true;$('seqPlanApply').disabled=true;}
function seqPlanCurrent(){const p=seqProductionPlan;return p&&p.id===studio.id&&p.epoch===seqEpoch&&p.data.revision===seqState?.revision&&p.data.layer===$('seqCueTrack').value&&p.data.style===$('seqPlanStyle').value&&p.data.finish===$('seqPlanFinish').checked&&p.lrc===$('seqPlanLyrics').value&&p.lyricsKey===seqVocalPlanKey();}
function seqCueChoices(){const el=$('seqCueTrack'),old=el.value,rows=seqState?.state.layers.filter(x=>['music','stem'].includes(x.kind)&&x.gain>0)||[];el.replaceChildren(...rows.map(x=>new Option(x.asset+' · '+seqSecs(x.at)+'s',x.id)));if(rows.some(x=>x.id===old))el.value=old;$('seqCueReview').disabled=!seqState||!!seqState.media_error||seqBusy||!rows.length;
$('seqPlanReview').disabled=$('seqCueReview').disabled;$('seqPlanStyle').disabled=seqBusy||!rows.length;$('seqCueTrack').disabled=seqBusy||!rows.length;$('seqPlanFinish').disabled=seqBusy||!rows.length;$('seqPlanLyrics').disabled=seqBusy||!rows.length;
const availableLyrics=seqVocalLyricsForPlan();$('seqPlanUseVocal').disabled=seqBusy||studio.busy||!availableLyrics.length;if(!availableLyrics.length)$('seqPlanUseVocal').checked=false;
if(seqProductionPlan&&!seqPlanCurrent())seqPlanClear();
$('seqPlanSave').disabled=seqBusy||!seqPlanCurrent();$('seqPlanApply').disabled=seqBusy||!seqPlanCurrent()||!seqProductionPlan.data.action;
}
async function seqCueReview(){if(!seqState||seqBusy||studio.busy)return;const id=studio.id,t=seqEpoch,revision=seqState.revision,root=$('seqCueResult'),instruction=$('seqCueTrack').value;if(!instruction)return;seqBusy=true;seqDraw();root.textContent='Analyzing soundtrack onsets…';try{const r=await post('/api/projects/'+id+'/sequence/cue-review',{revision,instruction});if(id!==studio.id||t!==seqEpoch||seqState?.revision!==revision)return;const changed=r.suggestions.filter(x=>x.delta_frames);root.textContent=r.cues.length+' onsets · '+changed.length+' proposed cut changes. '+r.notice;for(const x of changed){const line=document.createElement('div');line.textContent=seqSecs(x.original_frame)+'s → '+seqSecs(x.suggested_frame)+'s';root.append(line);}}catch(e){if(t===seqEpoch)root.textContent=e.message;}finally{seqBusy=false;if(t===seqEpoch)seqDraw();}}
async function seqPlanReview(){
 if(!seqState||seqBusy||studio.busy)return;const id=studio.id,epoch=seqEpoch,revision=seqState.revision,music_layer=$('seqCueTrack').value,style=$('seqPlanStyle').value,finish=$('seqPlanFinish').checked,lrc=$('seqPlanLyrics').value,lyricsKey=seqVocalPlanKey(),root=$('seqPlanResult');if(!music_layer)return;
 seqPlanClear();seqBusy=true;seqDraw();root.textContent='Analyzing soundtrack and proposing shots…';
 try{const data=await post('/api/projects/'+id+'/sequence/production-plan',{revision,music_layer,style,finish,lrc,lyrics:JSON.parse(lyricsKey)});if(id!==studio.id||epoch!==seqEpoch||revision!==seqState?.revision)return;
 seqProductionPlan={id,epoch,data,lrc,lyricsKey};const summary=document.createElement('strong');summary.textContent=(data.rhythm.bpm?data.rhythm.bpm+' BPM estimate'+(data.rhythm.tempo_mode==='adaptive'?' · adaptive tempo':''):'Tempo uncertain')+' · '+data.sections.length+' sections · '+data.shots.length+' proposed shots · '+(data.action?.actions.length||0)+' available cutaways';root.replaceChildren(summary);
 if(data.lyric_timing){const note=document.createElement('div');note.textContent=data.lyrics.length+' imported lyric lines · '+data.lyric_timing;root.append(note);}
 for(const s of data.shots.slice(0,24)){const line=document.createElement('div');line.className='production-shot';line.textContent=seqSecs(s.start+data.timeline_start)+'–'+seqSecs(s.end+data.timeline_start)+'s · '+s.framing+' · '+s.motion+(s.review_lyric_split?' · Review lyric split':'');root.append(line);}
 if(data.shots.length>24){const more=document.createElement('div');more.textContent='Export JSON for all shots and effect curves.';root.append(more);}
 for(const a of data.action?.actions||[]){const line=document.createElement('div');line.className='production-take';line.textContent='Available cutaway: '+a.layer.asset+' at '+seqSecs(a.layer.at)+'s · '+a.layer.camera.length+' camera keys'+(a.layer.effects?' · '+a.layer.effects.length+' finishing keys':'');const q=data.take_evidence?.find(x=>x.asset===a.layer.asset);if(q){line.textContent+=' · quality '+q.quality.toFixed(2);if(q.palette_similarity!==undefined)line.textContent+=' · palette '+q.palette_similarity.toFixed(2);}root.append(line);}
 }catch(e){if(epoch===seqEpoch)root.textContent=e.message||String(e);}finally{seqBusy=false;if(epoch===seqEpoch)seqDraw();}
}
on('seqPlanReview','click',seqPlanReview);on('seqPlanStyle','change',seqPlanClear);on('seqCueTrack','change',()=>{seqPlanClear();seqCueChoices();});on('seqPlanFinish','change',seqPlanClear);on('seqPlanLyrics','input',()=>{seqPlanClear();seqCueChoices();});on('seqPlanUseVocal','change',seqPlanClear);on('seqFxClear','click',()=>{$('seqFxKeys').value='';});
on('seqPlanSave','click',()=>{if(!seqPlanCurrent()||seqBusy)return;const url=URL.createObjectURL(new Blob([JSON.stringify(seqProductionPlan.data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='skell-production-plan.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
on('seqPlanApply','click',()=>{if(seqPlanCurrent()&&!seqBusy&&seqProductionPlan.data.action)seqMutate(seqProductionPlan.data.action);});
let seqAnalogPlan=null;
function seqAnalogConfig(){return {strength:Number($('seqAnalogStrength').value),seed:Number($('seqAnalogSeed').value),matte:$('seqAnalogMatte').checked,outro:$('seqAnalogOutro').value===''?null:Math.round(Number($('seqAnalogOutro').value)*30),music_layer:$('seqAnalogBeats').checked?$('seqCueTrack').value:'',emblem:$('seqAnalogEmblem').value};}
function seqAnalogKey(){return JSON.stringify([studio.id,seqEpoch,seqState?.revision,seqAnalogConfig()]);}
let seqAnalogPreviewToken=0;
function seqAnalogPreviewClear(){++seqAnalogPreviewToken;$('seqAnalogPreview').hidden=true;$('seqAnalogPreviewImage').hidden=true;$('seqAnalogPreviewImage').removeAttribute('src');$('seqAnalogPreviewStatus').textContent='';}
function seqAnalogClear(){seqAnalogPlan=null;$('seqAnalogEvents').replaceChildren();$('seqAnalogStatus').textContent='';seqAnalogPreviewClear();}
async function seqAnalogPreviewEvent(event){
 if(!seqAnalogPlan||seqAnalogPlan.key!==seqAnalogKey()||seqBusy||studio.busy||!event.enabled)return;
 const plan=seqAnalogPlan,id=studio.id,epoch=seqEpoch,revision=seqState.revision,finish=plan.action.op==='batch'?plan.action.actions.find(x=>x.op==='analog-ritual'):plan.action;
 const chosen=plan.events.filter(e=>e.enabled),index=chosen.indexOf(event),treatment={...finish.treatment,events:chosen.map(({enabled,...e})=>e)};
 seqAnalogPreviewClear();const token=seqAnalogPreviewToken;seqBusy=true;seqDraw();$('seqAnalogPreview').hidden=false;$('seqAnalogPreviewStatus').textContent='Rendering actual optical frame…';
 try{const r=await post('/api/projects/'+id+'/sequence/analog-preview',{revision,treatment,index});if(token!==seqAnalogPreviewToken||plan!==seqAnalogPlan||epoch!==seqEpoch)return;const img=$('seqAnalogPreviewImage');img.src=r.image;img.hidden=false;$('seqAnalogPreviewStatus').textContent='Original · left / '+event.kind+' · right · '+seqSecs(r.at)+'s. '+r.scope;}
 catch(e){if(token===seqAnalogPreviewToken&&epoch===seqEpoch)$('seqAnalogPreviewStatus').textContent=e.message||String(e);}
 finally{if(epoch===seqEpoch){seqBusy=false;seqDraw();}}
}

function seqAnalogSync(){const valid=!!seqState&&!seqState.media_error&&!seqBusy&&!studio.busy;seqStemOptions($('seqAnalogEmblem'),seqAssets.filter(x=>x.emblem_take).map(x=>[x.id,'Emblem · '+x.id.slice(-8)]),'No additional emblem');for(const id of ['seqAnalogStrength','seqAnalogSeed','seqAnalogOutro','seqAnalogMatte','seqAnalogBeats','seqAnalogEmblem'])$(id).disabled=!valid;if(seqAnalogPlan&&seqAnalogPlan.key!==seqAnalogKey())seqAnalogClear();$('seqAnalogReview').disabled=!valid;$('seqAnalogApply').disabled=!valid||!seqAnalogPlan;$('seqAnalogRemove').disabled=!valid||!seqState?.state.analog_ritual;$('seqAnalogEvents').querySelectorAll('button,input,select').forEach(el=>el.disabled=!valid);if(!seqAnalogPlan&&!$('seqAnalogStatus').textContent&&seqState?.state.analog_ritual)$('seqAnalogStatus').textContent='Saved treatment · '+seqState.state.analog_ritual.events.length+' optical events';}
async function seqAnalogReview(){if(!seqState||seqBusy||studio.busy)return;const id=studio.id,epoch=seqEpoch,revision=seqState.revision,key=seqAnalogKey(),root=$('seqAnalogStatus');seqAnalogClear();seqBusy=true;seqDraw();root.textContent='Inspecting visible source timing…';try{const r=await post('/api/projects/'+id+'/sequence/analog-review',{revision,...seqAnalogConfig()});if(epoch!==seqEpoch||id!==studio.id||key!==seqAnalogKey())return;seqAnalogPlan={key,action:r.action,events:r.treatment.events.map(e=>({...e,enabled:true}))};root.textContent=r.visual.cuts.length+' cut candidates · '+r.visual.flashes.length+' short flash candidates · '+r.treatment.events.length+' proposed optical accents · '+r.branding_placements.length+' emblem placements'+(r.beat_near_cuts===null?'':' · '+r.beat_near_cuts+' near estimated beats');const list=$('seqAnalogEvents');for(const e of seqAnalogPlan.events){const line=document.createElement('div');line.className='analog-event';const label=document.createElement('label'),check=document.createElement('input');check.type='checkbox';check.checked=true;check.onchange=()=>{e.enabled=check.checked;seqAnalogPreviewClear();};label.append(check,document.createTextNode(' '+seqSecs(e.at)+'–'+seqSecs(e.at+e.length)+'s'));line.append(label);const composition=e.kind.startsWith('mirror-')||e.kind==='diptych'||e.kind==='echo';const method=document.createElement('select');method.setAttribute('aria-label','Optical event type');const methods=composition?[['mirror-left','Mirror left'],['mirror-right','Mirror right'],['diptych','Full-picture double'],['echo','Double exposure']]:[['leader','Film leader'],['burn','Film burn']];method.replaceChildren(...methods.map(([value,name])=>new Option(name,value)));method.value=e.kind;line.append(method);const crop=document.createElement('select');crop.setAttribute('aria-label','Mirror crop center');crop.replaceChildren(...[.25,.375,.5,.625,.75].map(x=>new Option(Math.round(x*100)+'% crop',String(x))));const syncCrop=()=>{crop.hidden=!e.kind.startsWith('mirror-');if(crop.hidden)delete e.anchor;else{e.anchor=Math.round((e.anchor??.5)*8)/8;crop.value=String(e.anchor);}};syncCrop();crop.onchange=()=>{e.anchor=Number(crop.value);seqAnalogPreviewClear();};method.onchange=()=>{e.kind=method.value;syncCrop();seqAnalogPreviewClear();};line.append(crop);const preview=document.createElement('button');preview.type='button';preview.className='ghost-btn';preview.textContent='Preview';preview.onclick=()=>seqAnalogPreviewEvent(e);line.append(preview);list.append(line);}const note=document.createElement('p');note.textContent='Quiet outro '+seqSecs(r.outro_frames)+'s. '+r.notice;list.append(note);}catch(e){if(epoch===seqEpoch)root.textContent=e.message||String(e);}finally{if(epoch===seqEpoch){seqBusy=false;seqDraw();}}}
for(const id of ['seqAnalogStrength','seqAnalogSeed','seqAnalogOutro','seqAnalogMatte','seqAnalogBeats','seqAnalogEmblem','seqCueTrack'])on(id,'input',()=>{seqAnalogClear();seqAnalogSync();});on('seqAnalogReview','click',seqAnalogReview);on('seqAnalogApply','click',()=>{if(seqAnalogPlan?.key!==seqAnalogKey())return;const plan=seqAnalogPlan,action=JSON.parse(JSON.stringify(plan.action)),finish=action.op==='batch'?action.actions.find(x=>x.op==='analog-ritual'):action;finish.treatment.events=plan.events.filter(e=>e.enabled).map(({enabled,...e})=>e);seqMutate(action);});on('seqAnalogRemove','click',()=>seqMutate({op:'analog-ritual',treatment:null}));
let seqStemPlan=null,seqStemAlignment=null;
function seqStemAlignClear(){seqStemAlignment=null;$('seqStemAlignStatus').replaceChildren();}
function seqStemAlignKey(){return JSON.stringify([seqEpoch,seqState?.revision,$('seqStemMix').value,seqStemRows().map(r=>[r.querySelector('.stem-camera').value,r.querySelector('.stem-camera-offset').value])]);}
function seqStemInvalidate(){seqStemPlan=null;$('seqStemResult').replaceChildren();$('seqStemApply').disabled=true;}
function seqStemOptions(el,items,placeholder){const old=el.value;const signature=JSON.stringify(items);if(el.dataset.options===signature)return;el.dataset.options=signature;el.replaceChildren(new Option(placeholder,''),...items.map(([id,name])=>new Option(name,id)));if(items.some(x=>x[0]===old))el.value=old;}
function seqStemRows(){return [...$('seqStemPairs').children];}
function seqStemRead(){return {mix_layer:$('seqStemMix').value,min_beats:Number($('seqStemBeats').value),pairs:seqStemRows().map(row=>({stem:row.querySelector('.stem-audio').value,stem_offset:Math.round(Number(row.querySelector('.stem-audio-offset').value)*30),camera:row.querySelector('.stem-camera').value,camera_offset:Math.round(Number(row.querySelector('.stem-camera-offset').value)*30)}))};}
function seqStemCurrent(){return seqStemPlan&&seqStemPlan.id===studio.id&&seqStemPlan.epoch===seqEpoch&&seqStemPlan.revision===seqState?.revision&&seqStemPlan.config===JSON.stringify(seqStemRead());}
function seqStemPair(){
 const row=document.createElement('div');row.className='stem-pair';
 const fields=document.createElement('div');fields.className='board-fields';
 for(const [title,klass,type] of [['Analysis stem','stem-audio','select'],['Stem source (s)','stem-audio-offset','number'],['Camera angle','stem-camera','select'],['Camera source (s)','stem-camera-offset','number']]){
 const label=document.createElement('label');label.textContent=title;const input=document.createElement(type==='select'?'select':'input');input.className=klass;
 if(type==='number'){input.type='number';input.min='0';input.step='.033333';input.value='0';}
 input.addEventListener('input',()=>{seqStemInvalidate();seqStemSync();});label.append(input);fields.append(label);
 }
 const top=document.createElement('div');top.className='stem-pair-head';const title=document.createElement('strong');title.className='stem-pair-title';const remove=document.createElement('button');remove.type='button';remove.className='ghost-btn stem-remove';remove.textContent='Remove';remove.onclick=()=>{if(seqBusy||seqStemRows().length<=2)return;row.remove();seqStemInvalidate();seqStemSync();};top.append(title,remove);row.append(top,fields);$('seqStemPairs').append(row);
}
function seqStemReset(){seqStemAlignClear();seqStemInvalidate();$('seqStemPairs').replaceChildren();$('seqStemMix').replaceChildren();delete $('seqStemMix').dataset.options;$('seqStemBeats').value=4;seqStemPair();seqStemPair();}
function seqCaptionSync(){const busy=seqBusy||studio.busy;$('seqCaptionStyle').disabled=busy||!seqState;$('seqCaptionWords').disabled=busy||!seqState||$('seqCaptionStyle').value==='off';}
function seqStemSync(){
 const valid=!!seqState&&!seqState.media_error&&!seqBusy&&!studio.busy;
 if(!seqStemRows().length){seqStemPair();seqStemPair();}
 const mixes=seqState?.state.layers.filter(x=>['music','stem'].includes(x.kind)&&x.gain>0)||[];
 seqStemOptions($('seqStemMix'),mixes.map(x=>[x.id,x.asset+' · '+seqSecs(x.at)+'s']),'Choose mix');
 const mix=mixes.find(x=>x.id===$('seqStemMix').value),stems=seqAssets.filter(x=>x.has_audio&&x.id!==mix?.asset&&x.id!=='source'),cameras=seqAssets.filter(x=>x.id!=='source'&&x.has_video&&!x.music&&!x.scene_direction);
 const rows=seqStemRows();
 rows.forEach((row,i)=>{
 row.querySelector('.stem-pair-title').textContent='Pair '+(i+1);
 seqStemOptions(row.querySelector('.stem-audio'),stems.map(x=>[x.id,x.id]),'Choose stem');
 seqStemOptions(row.querySelector('.stem-camera'),cameras.map(x=>[x.id,x.id]),'Choose camera');
 row.querySelectorAll('input,select,button').forEach(x=>x.disabled=!valid||(x.classList.contains('stem-remove')&&rows.length<=2));
 });
 const config=seqStemRead(),complete=!!mix&&config.pairs.every(p=>p.stem&&p.camera&&p.stem_offset>=0&&p.camera_offset>=0)&&new Set(config.pairs.map(p=>p.stem)).size===rows.length&&Number.isInteger(config.min_beats)&&config.min_beats>=1&&config.min_beats<=16;
 if(seqStemPlan&&!seqStemCurrent())seqStemInvalidate();
 $('seqStemMix').disabled=!valid;$('seqStemBeats').disabled=!valid;$('seqStemAdd').disabled=!valid||rows.length>=6;
 if(seqStemAlignment&&seqStemAlignment.key!==seqStemAlignKey())seqStemAlignClear();
 $('seqStemAlign').disabled=!valid||!mix||mix.length<180||mix.length>14400||!config.pairs.every(p=>p.camera)||!config.pairs.some(p=>cameras.some(c=>c.id===p.camera&&c.has_audio));
 $('seqStemReview').disabled=!valid||!complete;$('seqStemApply').disabled=!valid||!seqStemCurrent();
 seqCaptionSync();
}
async function seqStemAlignRun(){
 if(!seqState||seqBusy||studio.busy||$('seqStemAlign').disabled)return;
 const id=studio.id,epoch=seqEpoch,revision=seqState.revision,key=seqStemAlignKey(),config=seqStemRead(),root=$('seqStemAlignStatus');
 seqStemAlignClear();seqStemInvalidate();seqBusy=true;studio.busy=true;seqDraw();root.textContent='Matching recorded scratch audio…';
 try{
 const r=await post('/api/projects/'+id+'/sequence/stem-sync',{revision,mix_layer:config.mix_layer,cameras:[...new Set(config.pairs.map(p=>p.camera))]});
 const job=await runJob(r.job_id,j=>{if(id===studio.id&&epoch===seqEpoch)showStatus(root,j);});
 if(id!==studio.id||epoch!==seqEpoch||key!==seqStemAlignKey())return;
 const out=job.outputs,versions={[out.mix_asset]:out.mix_version};let matched=0;
 for(const row of seqStemRows()){const m=out.results.find(x=>x.camera===row.querySelector('.stem-camera').value);if(m?.offset!=null){row.querySelector('.stem-camera-offset').value=(m.offset/30).toFixed(6);versions[m.camera]=m.version;matched++;}}
 seqStemAlignment={key:seqStemAlignKey(),versions:matched?versions:{}};
 root.replaceChildren(document.createTextNode(matched+' camera offsets filled · review before planning'));
 for(const m of out.results){const line=document.createElement('div');line.textContent=m.camera+': '+(m.offset==null?(m.reason||'No confident match'):(m.offset/30).toFixed(3)+'s · match '+m.score.toFixed(2)+' · '+m.resolution_ms.toFixed(0)+' ms analysis resolution');root.append(line);}
 }catch(e){if(id===studio.id&&epoch===seqEpoch)root.textContent=e.message||String(e);}finally{seqBusy=false;studio.busy=false;if(id===studio.id&&epoch===seqEpoch)seqDraw();}
}
on('seqStemAlign','click',seqStemAlignRun);
async function seqStemReview(){
 if(!seqState||seqBusy||studio.busy||$('seqStemReview').disabled)return;
 const id=studio.id,epoch=seqEpoch,revision=seqState.revision,config=seqStemRead(),root=$('seqStemResult');
 seqStemInvalidate();seqBusy=true;seqDraw();root.textContent='Analyzing mix and stem energy…';
 try{const data=await post('/api/projects/'+id+'/sequence/stem-plan',{revision,...config,sync_versions:seqStemAlignment?.key===seqStemAlignKey()?seqStemAlignment.versions:{}});if(id!==studio.id||epoch!==seqEpoch||seqState?.revision!==revision)return;
 seqStemPlan={id,epoch,revision,config:JSON.stringify(config),data};const heading=document.createElement('strong');heading.textContent=data.rhythm.bpm+' BPM estimate'+(data.rhythm.tempo_mode==='adaptive'?' · adaptive tempo':'')+' · '+data.shots.length+' synchronized shots';root.replaceChildren(heading);
 for(const s of data.shots.slice(0,16)){const row=document.createElement('div');row.className='production-shot';row.textContent=seqSecs(data.timeline_start+s.start)+'–'+seqSecs(data.timeline_start+s.end)+'s · '+s.camera+' ← '+s.stem+' · source '+seqSecs(s.source_start)+'s';root.append(row);}
 if(data.shots.length>16){const more=document.createElement('div');more.textContent='Plus '+(data.shots.length-16)+' further shots.';root.append(more);}
 }catch(e){if(id===studio.id&&epoch===seqEpoch)root.textContent=e.message||String(e);}finally{seqBusy=false;if(id===studio.id&&epoch===seqEpoch)seqDraw();}
}
on('seqStemMix','change',()=>{seqStemInvalidate();seqStemSync();});on('seqStemBeats','input',()=>{seqStemInvalidate();seqStemSync();});on('seqStemAdd','click',()=>{if(!seqBusy&&seqStemRows().length<6){seqStemPair();seqStemInvalidate();seqStemSync();}});
on('seqStemReview','click',seqStemReview);on('seqStemApply','click',()=>{if(seqStemCurrent()&&!seqBusy)seqMutate(seqStemPlan.data.action);});
on('seqCaptionStyle','change',seqCaptionSync);
let seqNlePlan=null;
function seqNleClear(){seqNlePlan=null;$('seqNleStatus').replaceChildren();$('seqNleXml').disabled=true;$('seqNleReport').disabled=true;}
function seqNleCurrent(){return seqNlePlan&&seqNlePlan.id===studio.id&&seqNlePlan.epoch===seqEpoch&&seqNlePlan.revision===seqState?.revision&&seqNlePlan.format===$('seqFormat').value;}
function seqNleSync(){const valid=!!seqState&&!seqState.media_error&&!seqBusy&&!studio.busy;if(seqNlePlan&&!seqNleCurrent())seqNleClear();$('seqNleReview').disabled=!valid;$('seqNleXml').disabled=$('seqNleReport').disabled=!valid||!seqNleCurrent();}
function seqSaveBlob(text,type,name){const url=URL.createObjectURL(new Blob([text],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
async function seqNleReview(){
 if(!seqState||seqBusy||studio.busy||seqState.media_error)return;
 const id=studio.id,epoch=seqEpoch,revision=seqState.revision,format=$('seqFormat').value,root=$('seqNleStatus');
 seqNleClear();seqBusy=true;seqDraw();root.textContent='Inspecting original source timing…';
 try{const data=await post('/api/projects/'+id+'/sequence/interchange',{revision,format});if(id!==studio.id||epoch!==seqEpoch||revision!==seqState?.revision||format!==$('seqFormat').value)return;
 seqNlePlan={id,epoch,revision,format,data};const head=document.createElement('strong');head.textContent=data.report.clips.length+' editable clips · '+seqSecs(data.report.frames)+'s · 30 fps';root.replaceChildren(head);
 for(const warning of data.report.warnings){const p=document.createElement('div');p.className='nle-warning';p.textContent=warning;root.append(p);}
 }catch(e){if(id===studio.id&&epoch===seqEpoch)root.textContent=e.message||String(e);}finally{seqBusy=false;if(id===studio.id&&epoch===seqEpoch)seqDraw();}
}
on('seqNleReview','click',seqNleReview);
on('seqNleXml','click',()=>{if(seqNleCurrent()&&!seqBusy)seqSaveBlob(seqNlePlan.data.xml,'application/xml','SkellMotion-RoughCut.xml');});
on('seqNleReport','click',()=>{if(seqNleCurrent()&&!seqBusy)seqSaveBlob(JSON.stringify(seqNlePlan.data.report,null,2),'application/json','SkellMotion-Conform.json');});
on('seqFormat','change',()=>{seqNleClear();seqNleSync();});
let seqBlenderTemplates=[],seqComfyTemplates=[];
function seqGeneratedClear(prefix){const v=$(prefix+'Video');v.pause();v.hidden=true;v.controls=false;delete v.dataset.preview;v.removeAttribute('src');v.removeAttribute('poster');v.load();$(prefix+'Play').hidden=true;}
function seqGeneratedShow(prefix,url){seqGeneratedClear(prefix);const v=$(prefix+'Video');v.dataset.preview=url;v.preload='none';v.setAttribute('poster',url+'?poster=true');v.hidden=false;$(prefix+'Play').hidden=false;}
for(const prefix of ['seqBlender','seqComfy','seqEmblem','seqPortrait'])on(prefix+'Play','click',()=>{const v=$(prefix+'Video'),url=v.dataset.preview;if(!url)return;v.preload='auto';v.controls=true;v.src=url;$(prefix+'Play').hidden=true;v.play().catch(()=>{if(v.dataset.preview===url)$(prefix+'Play').hidden=false;});});
function seqBlenderClear(){seqGeneratedClear('seqBlender');$('seqBlenderStatus').textContent='';}
function seqBlenderShow(url){seqGeneratedShow('seqBlender',url);}
function seqBlenderSync(current,shot){
 const picker=$('seqBlenderTemplate');seqStemOptions(picker,seqBlenderTemplates.map(x=>[x,x]),'Choose installed scene');
 const ready=current&&shot&&shot.end-shot.start>=24&&shot.end-shot.start<=180&&shot.takes.length<8&&!seqBoard?.data.review.issues.length&&!!picker.value;
 picker.disabled=!current||!seqBlenderTemplates.length;$('seqBlenderFormat').disabled=!current||!seqBlenderTemplates.length;$('seqBlenderVariant').disabled=!current||!seqBlenderTemplates.length;$('seqBlenderGenerate').disabled=!ready;
 if(!seqBlenderTemplates.length)$('seqBlenderStatus').textContent='No trusted Blender scenes configured. Set SKELL_BLENDER and SKELL_BLENDER_TEMPLATES on the local server.';
}
function seqComfyClear(){seqGeneratedClear('seqComfy');$('seqComfyStatus').textContent='';}
function seqComfyShow(url){seqGeneratedShow('seqComfy',url);}
function seqComfySync(current,shot){
 const picker=$('seqComfyTemplate'),count=shot?.references.length||0,options=seqComfyTemplates.filter(t=>t.references===count);
 seqStemOptions(picker,options.map(t=>[t.id,t.id+' · '+t.width+'×'+t.height+' · '+t.references+' refs']),'Choose compatible workflow');
 const seed=Number($('seqComfySeed').value),ready=current&&shot&&shot.end-shot.start>=24&&shot.end-shot.start<=180&&shot.takes.length<8&&!seqBoard?.data.review.issues.length&&!!picker.value&&!!$('seqComfyPrompt').value.trim()&&Number.isInteger(seed)&&seed>=0&&seed<=999999999;
 const names=shot?.references.map(id=>seqBoard.data.board.references.find(r=>r.id===id)?.name||id)||[];
 $('seqComfyRefs').textContent=count?count+' assigned references: '+names.join(', '):'No assigned references; choose a text-only workflow.';
 picker.disabled=!current||!options.length;$('seqComfyPrompt').disabled=!current;$('seqComfySeed').disabled=!current;$('seqComfyGenerate').disabled=!ready;$('seqComfyPreflight').disabled=!current||!picker.value;
 if(!seqComfyTemplates.length)$('seqComfyStatus').textContent='No local workflows configured. Set SKELL_COMFY_PORT and SKELL_COMFY_WORKFLOWS on the server.';
 else if(!options.length)$('seqComfyStatus').textContent='No installed workflow accepts all '+count+' assigned references.';
}
function seqEmblemClear(){seqGeneratedClear('seqEmblem');$('seqEmblemStatus').textContent='';}
function seqEmblemShow(url){seqGeneratedShow('seqEmblem',url);}
function seqEmblemSync(current,shot){
 const configured=!!seqState?.emblem_configured,n=shot?shot.end-shot.start:0,ready=current&&configured&&n>=24&&n<=180&&shot.takes.length<8&&!seqBoard.data.review.issues.length;
 for(const id of ['seqEmblemFormat','seqEmblemMotion','seqEmblemFinish'])$(id).disabled=!current||!configured;
 $('seqEmblemGenerate').disabled=!ready;
 $('seqEmblemClock').textContent=shot?shot.framing+' · '+n+' frames · '+seqSecs(n)+'s · picture only':'Select a storyboard shot.';
 if(!configured)$('seqEmblemStatus').textContent='Set SKELL_EMBLEM_PYTHON to an installed optional rendering environment on the server.';
}
on('seqEmblemGenerate','click',()=>seqGenerateTake('emblem'));
function seqPortraitClear(){seqGeneratedClear('seqPortrait');$('seqPortraitStatus').textContent='';}
function seqPortraitShow(url){seqGeneratedShow('seqPortrait',url);}
function seqPortraitSync(current,shot){
 const board=seqBoard?.data.board,track=board?.soundtrack,at=(track?.at||0)+(shot?.start||0),n=shot?shot.end-shot.start:0;
 const refs=(board?.references||[]).filter(r=>r.kind==='character'&&shot?.references.includes(r.id));
 const layers=(seqState?.state.layers||[]).filter(x=>['music','stem'].includes(x.kind)&&x.gain>0&&x.at<=at&&x.at+x.length>=at+n&&seqAssets.some(a=>a.id===x.asset&&a.has_audio));
 seqStemOptions($('seqPortraitReference'),refs.map(r=>[r.id,r.name]),'Choose assigned portrait');
 seqStemOptions($('seqPortraitAudio'),layers.map(x=>[x.id,x.id+' · '+x.asset]),'Choose isolated vocal or dialogue');
 const configured=!!seqState?.talkinghead_configured,motion=Number($('seqPortraitMotion').value),ready=current&&configured&&n>=24&&n<=180&&shot.takes.length<8&&!seqBoard.data.review.issues.length&&!!$('seqPortraitReference').value&&!!$('seqPortraitAudio').value&&$('seqPortraitMotion').value!==''&&Number.isFinite(motion)&&motion>=0&&motion<=2;
 for(const id of ['seqPortraitReference','seqPortraitAudio','seqPortraitLayout','seqPortraitEmotion','seqPortraitMotion','seqPortraitGestures'])$(id).disabled=!current||!configured;
 $('seqPortraitGenerate').disabled=!ready;
 $('seqPortraitClock').textContent=shot?'Timeline '+seqSecs(at)+'–'+seqSecs(at+n)+'s · '+n+' frames · audio stays in the edit.':'Select a storyboard shot.';
 if(!configured)$('seqPortraitStatus').textContent='Set SKELL_TALKINGHEAD_PORT on the server to use this optional provider.';
 else if(current&&(!refs.length||!layers.length))$('seqPortraitStatus').textContent='Assign a character reference and a vocal layer covering the entire shot.';
}
for(const key of ['seqPortraitReference','seqPortraitAudio','seqPortraitLayout','seqPortraitEmotion','seqPortraitMotion','seqPortraitGestures'])on(key,'input',()=>seqBoardSync());
on('seqPortraitGenerate','click',()=>seqGenerateTake('talkinghead'));
async function seqGenerateTake(provider){
 const isComfy=provider==='comfy',isPortrait=provider==='talkinghead',isEmblem=provider==='emblem',prefix=isEmblem?'seqEmblem':isPortrait?'seqPortrait':isComfy?'seqComfy':'seqBlender',clear=isEmblem?seqEmblemClear:isPortrait?seqPortraitClear:isComfy?seqComfyClear:seqBlenderClear,show=isEmblem?seqEmblemShow:isPortrait?seqPortraitShow:isComfy?seqComfyShow:seqBlenderShow;
 if(!seqBoardCurrent()||seqBusy||studio.busy||$(prefix+'Generate').disabled)return;
 const id=studio.id,epoch=seqEpoch,revision=seqState.revision,board_revision=seqBoard.data.board.revision,shot=seqBoardShot().id,template=(isPortrait||isEmblem)?undefined:$(prefix+'Template').value,root=$(prefix+'Status');
 const options=isEmblem?{format:$('seqEmblemFormat').value,motion:$('seqEmblemMotion').value,finish:$('seqEmblemFinish').value}:isPortrait?{reference:$('seqPortraitReference').value,audio_layer:$('seqPortraitAudio').value,layout:$('seqPortraitLayout').value,emotion:$('seqPortraitEmotion').value,head_motion:Number($('seqPortraitMotion').value),gestures:$('seqPortraitGestures').checked}:isComfy?{prompt:$('seqComfyPrompt').value.trim(),seed:Number($('seqComfySeed').value)}:{format:$('seqBlenderFormat').value,variant:Number($('seqBlenderVariant').value)};
 clear();seqBusy=true;studio.busy=true;seqDraw();root.textContent=isEmblem?'Rendering 3D emblem…':isPortrait?'Preparing vocal and portrait…':isComfy?'Preparing local generation…':'Preparing Blender take…';
 let output=null,error='';
 try{const r=await post('/api/projects/'+id+'/sequence/'+provider+'-take',{revision,board_revision,shot,template,...options});
 const job=await runJob(r.job_id,j=>{if(id===studio.id&&epoch===seqEpoch)showStatus(root,j);});
 if(id===studio.id&&epoch===seqEpoch)output=job.outputs;
 }catch(e){error=e.message||String(e);}finally{studio.busy=false;seqBusy=false;}
 if(id!==studio.id||epoch!==seqEpoch)return;
 if(output){await seqLoad();if(id!==studio.id)return;await seqBoardRequest();if(id!==studio.id)return;
 if(seqBoardCurrent()){const picker=$('seqBoardShot');if([...picker.options].some(o=>o.value===String(shot)))picker.value=String(shot);seqBoardRenderShot();seqBoardTab('shots');}
 root.textContent=output.notice;show(output.video);
 }else{seqDraw();root.textContent=error;}
}
on('seqBlenderTemplate','change',()=>seqBoardSync());on('seqBlenderGenerate','click',()=>seqGenerateTake('blender'));
async function seqComfyPreflight(){
 if(seqBusy||studio.busy||$('seqComfyPreflight').disabled)return;
 const id=studio.id,epoch=seqEpoch,template=$('seqComfyTemplate').value,root=$('seqComfyStatus');
 seqBusy=true;seqDraw();root.textContent='Checking local node metadata…';
 let message='';
 try{const result=await api('/api/projects/'+id+'/sequence/comfy-preflight/'+encodeURIComponent(template));
 message=result.status==='compatible'?'Runtime node metadata compatible · '+result.classes_checked+' classes checked. Inference not verified.':(result.issues||[]).join('; ')||'Runtime not verified';
 }catch(e){message=e.message||String(e);}finally{seqBusy=false;if(epoch===seqEpoch&&id===studio.id){seqDraw();if(template===$('seqComfyTemplate').value)root.textContent=message;}}
}
on('seqComfyPreflight','click',seqComfyPreflight);
on('seqComfyTemplate','change',()=>{seqComfyClear();seqBoardSync();});on('seqComfySeed','input',()=>seqBoardSync());on('seqComfyPrompt','input',()=>seqBoardSync());on('seqComfyGenerate','click',()=>seqGenerateTake('comfy'));
let seqCampaignPlan=null;
function seqCampaignConfig(){return {direction:$('seqCampaignDirection').value.trim(),seed:Number($('seqCampaignSeed').value),limit:Number($('seqCampaignLimit').value),recipe_id:$('seqCampaignRecipe').value,creative_profile:$('seqCampaignProfile').value,mode:$('seqCampaignMode').value};}
function seqCampaignIdentity(){return JSON.stringify([studio.id,seqEpoch,seqState?.revision,seqBoard?.data.board.revision,seqCampaignConfig()]);}
function seqCampaignInvalidate(){seqCampaignPlan=null;$('seqCampaignJobs').replaceChildren();$('seqCampaignStatus').textContent='';$('seqCampaignRun').disabled=true;}
function seqCampaignSync(current){
 seqStemOptions($('seqCampaignRecipe'),seqComfyTemplates.map(t=>[t.id,t.id+' · '+t.width+'×'+t.height+' · '+t.references+' refs']),'Auto · lowest compatible workload');
 $('seqCampaignRecipe').disabled=!current||!seqComfyTemplates.length;$('seqCampaignProfile').disabled=!current;$('seqCampaignMode').disabled=!current;
 const config=seqCampaignConfig();
 if(seqCampaignPlan&&seqCampaignPlan.identity!==seqCampaignIdentity())seqCampaignInvalidate();
 const valid=current&&!!seqBoard?.data.board.shots.length&&!seqBoard.data.review.issues.length&&seqComfyTemplates.length>0;
 const ready=valid&&!!config.direction&&Number.isInteger(config.seed)&&config.seed>=0&&config.seed<=999999999;
 $('seqCampaignDirection').disabled=!current;$('seqCampaignSeed').disabled=!current;$('seqCampaignLimit').disabled=!current;
 $('seqCampaignReview').disabled=!ready;$('seqCampaignRun').disabled=!ready||!seqCampaignPlan?.data.jobs.length;
}
async function seqCampaignReview(){
 if($('seqCampaignReview').disabled||seqBusy||studio.busy)return;
 const id=studio.id,epoch=seqEpoch,identity=seqCampaignIdentity(),revision=seqState.revision,board_revision=seqBoard.data.board.revision,config=seqCampaignConfig(),root=$('seqCampaignStatus');
 seqCampaignInvalidate();seqBusy=true;seqDraw();root.textContent='Reviewing workflow compatibility and coverage…';
 try{
 const data=await post('/api/projects/'+id+'/sequence/generation-campaign',{revision,board_revision,...config});
 if(identity!==seqCampaignIdentity())return;
 seqCampaignPlan={identity,data};root.textContent=data.jobs.length+' queued · '+seqSecs(data.frames)+'s coverage · '+(data.recoveries||0)+' recoverable · '+seqSecs(data.render_frames??data.frames)+'s new render · '+data.skipped.length+' skipped/deferred. '+data.notice;
 const list=$('seqCampaignJobs');
 for(const job of data.jobs){const row=document.createElement('div');row.className='production-shot';row.textContent='Shot '+job.shot+' · '+(job.action==='recover'?'Reuse verified render '+job.asset:job.template+' · '+job.width+'×'+job.height+' · '+job.native_frames+' model frames')+(job.creative_role?' · '+job.creative_role:'')+(job.baseline_take?' · Challenge take '+job.baseline_take:'')+' · '+job.references.length+' ordered refs · seed '+job.seed;list.append(row);}
 for(const skipped of data.skipped.slice(0,12)){const row=document.createElement('div');row.className='clip-fine';row.textContent='Shot '+skipped.shot+': '+skipped.reason+(skipped.asset?' ('+skipped.asset+')':'');list.append(row);}
 }catch(e){if(id===studio.id&&epoch===seqEpoch)root.textContent=e.message||String(e);}
 finally{seqBusy=false;if(id===studio.id&&epoch===seqEpoch)seqDraw();}
}
async function seqCampaignRun(){
 if($('seqCampaignRun').disabled||seqBusy||studio.busy||!seqCampaignPlan)return;
 const id=studio.id,epoch=seqEpoch,revision=seqState.revision,board_revision=seqBoard.data.board.revision,config=seqCampaignConfig(),plan_id=seqCampaignPlan.data.plan_id,root=$('seqCampaignStatus');
 seqBusy=true;studio.busy=true;seqDraw();let message='';
 try{
 const r=await post('/api/projects/'+id+'/sequence/generation-campaign',{revision,board_revision,...config,plan_id});
 const job=await runJob(r.job_id,j=>{if(id===studio.id&&epoch===seqEpoch)showStatus(root,j);});
 message=job.outputs.notice+' '+job.outputs.completed.length+' completed.';
 }catch(e){message=(e.message||String(e))+' Review the board to resume; completed assets are retained.';}
 finally{seqBusy=false;studio.busy=false;}
 if(id!==studio.id||epoch!==seqEpoch)return;
 seqCampaignInvalidate();await seqLoad();if(id!==studio.id)return;await seqBoardRequest();if(id!==studio.id)return;root.textContent=message;
}
for(const key of ['seqCampaignDirection','seqCampaignSeed','seqCampaignLimit','seqCampaignRecipe','seqCampaignProfile','seqCampaignMode'])on(key,'input',()=>{seqCampaignInvalidate();seqBoardSync();});
on('seqCampaignReview','click',seqCampaignReview);on('seqCampaignRun','click',seqCampaignRun);
let seqCompareKey='';
function seqCompareClear(){seqCompareKey='';$('seqCompareImage').hidden=true;$('seqCompareImage').removeAttribute('src');$('seqCompareWarnings').replaceChildren();$('seqCompareStatus').textContent='';}
function seqCompareIdentity(){return JSON.stringify([studio.id,seqEpoch,seqState?.revision,seqBoard?.data.board.revision,seqBoardShot()?.id]);}
function seqCompareSync(current,shot){if(seqCompareKey&&seqCompareKey!==seqCompareIdentity())seqCompareClear();$('seqCompareRun').disabled=!current||!shot?.takes.length||!!seqBoard?.data.review.issues.length;}
async function seqCompareRun(){
 if(!seqBoardCurrent()||$('seqCompareRun').disabled)return;
 const key=seqCompareIdentity(),id=studio.id,epoch=seqEpoch,revision=seqState.revision,board_revision=seqBoard.data.board.revision,shot=seqBoardShot().id,root=$('seqCompareStatus');
 seqCompareClear();seqBusy=true;studio.busy=true;seqDraw();root.textContent='Decoding comparison frames…';
 try{const r=await post('/api/projects/'+id+'/sequence/take-comparison',{revision,board_revision,shot});const job=await runJob(r.job_id,j=>{if(id===studio.id&&epoch===seqEpoch)showStatus(root,j);});if(key!==seqCompareIdentity())return;
 const out=job.outputs;seqCompareKey=key;root.textContent=out.takes.length+' takes · '+out.references.length+' references · sampled at 8 fps';$('seqCompareImage').src=out.image;$('seqCompareImage').hidden=false;
 for(const t of out.takes){const line=document.createElement('div');line.textContent='Take '+t.id+': '+[t.black_ranges.length?t.black_ranges.length+' dark range(s)':'',t.still_ranges.length?t.still_ranges.length+' still range(s)':'',t.cut_candidates.length?t.cut_candidates.length+' internal cut(s)':''].filter(Boolean).join(' · ');if(line.textContent.endsWith(': '))line.textContent+='no sampled flags';$('seqCompareWarnings').append(line);}
 const appearance=out.appearance;if(appearance?.status==='sampled'){const section=document.createElement('div');section.className='board-direction-evidence';const heading=document.createElement('strong');heading.textContent='Neural appearance evidence · 3 sampled frames per take';section.append(heading);for(const t of appearance.takes){if(t.temporal){const temporal=document.createElement('div');temporal.textContent='Take '+t.id+' · adjacent-frame similarity minimum '+t.temporal.minimum.toFixed(3);section.append(temporal);}for(const g of t.gallery||[]){const row=document.createElement('div');row.textContent='Take '+t.id+' · '+g.kind+' gallery ('+g.reference_count+' refs) · best-view minimum '+g.minimum.toFixed(3);section.append(row);}for(const r of t.references){const line=document.createElement('div');line.textContent='Take '+t.id+' · '+r.kind+' '+r.name+' · median '+r.median.toFixed(3)+' · minimum '+r.minimum.toFixed(3);section.append(line);}}const notice=document.createElement('p');notice.textContent=appearance.notice+(appearance.sample_statistics?' '+appearance.sample_statistics.encoded+' unique model samples; '+appearance.sample_statistics.reused+' identical samples reused.':'');section.append(notice);$('seqCompareWarnings').append(section);}
 else if(appearance&&appearance.status!=='no_eligible_references'){const line=document.createElement('div');line.textContent=appearance.notice||'Neural appearance evidence not configured; decoded picture review remains available.';$('seqCompareWarnings').append(line);}
 }catch(e){if(id===studio.id&&epoch===seqEpoch)root.textContent=e.message||String(e);}finally{seqBusy=false;studio.busy=false;if(id===studio.id&&epoch===seqEpoch)seqDraw();}
}
on('seqCompareRun','click',seqCompareRun);
let seqScoutPlan=null;
function seqScoutClear(){seqScoutPlan=null;$('seqScoutResults').replaceChildren();$('seqScoutStatus').textContent='';$('seqScoutImage').hidden=true;$('seqScoutImage').removeAttribute('src');}
function seqScoutCurrent(){return !!seqScoutPlan&&seqBoardCurrent()&&seqScoutPlan.id===studio.id&&seqScoutPlan.epoch===seqEpoch&&seqScoutPlan.revision===seqState?.revision&&seqScoutPlan.boardRevision===seqBoard.data.board.revision&&seqScoutPlan.shot===seqBoardShot()?.id&&seqScoutPlan.query===$('seqScoutQuery').value.trim();}
function seqScoutSync(current,shot){
 if(seqScoutPlan&&!seqScoutCurrent())seqScoutClear();
 const ok=current&&shot&&shot.end-shot.start>=24&&shot.end-shot.start<=180&&shot.takes.length<8&&!seqBoard?.data.review.issues.length;
 $('seqScoutQuery').disabled=!current;$('seqScoutRun').disabled=!ok;
 $('seqScoutResults').querySelectorAll('button').forEach(b=>b.disabled=!ok||!seqScoutCurrent());
}
async function seqScoutRun(){
 if(!seqBoardCurrent()||seqBusy||studio.busy||$('seqScoutRun').disabled)return;
 const id=studio.id,epoch=seqEpoch,revision=seqState.revision,boardRevision=seqBoard.data.board.revision,shot=seqBoardShot().id,query=$('seqScoutQuery').value.trim(),root=$('seqScoutStatus');
 seqScoutClear();seqBusy=true;studio.busy=true;seqDraw();root.textContent='Scouting reviewed source ranges…';
 try{
 const r=await post('/api/projects/'+id+'/sequence/footage-scout',{revision,board_revision:boardRevision,shot,query});
 const job=await runJob(r.job_id,j=>{if(id===studio.id&&epoch===seqEpoch)showStatus(root,j);});
 if(id!==studio.id||epoch!==seqEpoch||revision!==seqState?.revision||boardRevision!==seqBoard?.data.board.revision)return;
 const out=job.outputs;seqScoutPlan={id,epoch,revision,boardRevision,shot,query,out};root.textContent=out.candidates.length+' candidate'+(out.candidates.length===1?'':'s')+' · '+out.regions+' region'+(out.regions===1?'':'s')+' · '+out.cache_hits+' cache hit'+(out.cache_hits===1?'':'s')+' · '+out.failed+' decode failure'+(out.failed===1?'':'s');
 const list=$('seqScoutResults');
 for(const candidate of out.candidates){const row=document.createElement('div');row.className='scout-candidate';const info=document.createElement('span');info.textContent=candidate.asset+' · '+seqSecs(candidate.offset)+'s · quality '+candidate.quality.toFixed(2)+(candidate.reference_source?' · reference source':'');const view=document.createElement('button');view.type='button';view.className='ghost-btn';view.textContent='View frame';view.onclick=()=>seqScoutPreview(candidate);const add=document.createElement('button');add.type='button';add.className='ghost-btn';add.textContent='Register take';add.onclick=()=>{if(seqScoutCurrent()&&!seqBusy)seqBoardRequest({op:'take',shot,asset:candidate.asset,offset:candidate.offset,expected_version:candidate.version});};row.append(info,view,add);list.append(row);}
 if(!out.candidates.length){const empty=document.createElement('p');empty.textContent='No qualifying unused window in the sampled regions. Try different tags or add footage.';list.append(empty);}
 }catch(e){if(id===studio.id&&epoch===seqEpoch)root.textContent=e.message||String(e);}finally{seqBusy=false;studio.busy=false;if(id===studio.id&&epoch===seqEpoch)seqDraw();}
}
async function seqScoutPreview(c){
 if(!seqScoutCurrent()||seqBusy)return;
 const plan=seqScoutPlan,root=$('seqScoutStatus');seqBusy=true;seqDraw();
 try{const out=await post('/api/projects/'+plan.id+'/sequence/footage-scout/frame',{revision:plan.revision,board_revision:plan.boardRevision,shot:plan.shot,query:plan.query,asset:c.asset,offset:c.offset,version:c.version});
 if(seqScoutPlan===plan&&seqScoutCurrent()){$('seqScoutImage').src=out.image;$('seqScoutImage').hidden=false;}
 }catch(e){if(seqScoutPlan===plan)root.textContent=e.message||String(e);}finally{seqBusy=false;if(plan.id===studio.id&&plan.epoch===seqEpoch)seqDraw();}
}
on('seqScoutRun','click',seqScoutRun);on('seqScoutQuery','input',()=>{seqScoutClear();seqBoardSync();});
let seqBoard=null;
function seqBoardTab(tab){
 $('seqBoardRefsPane').hidden=tab!=='refs';$('seqBoardShotsPane').hidden=tab!=='shots';
 $('seqBoardRefsTab').setAttribute('aria-pressed',String(tab==='refs'));$('seqBoardShotsTab').setAttribute('aria-pressed',String(tab==='shots'));
}
on('seqBoardRefsTab','click',()=>seqBoardTab('refs'));on('seqBoardShotsTab','click',()=>seqBoardTab('shots'));
function seqBoardCurrent(){return seqBoard&&seqBoard.id===studio.id&&seqBoard.epoch===seqEpoch&&seqBoard.revision===seqState?.revision&&!seqState.media_error;}
function seqBoardShot(){return seqBoard?.data.board.shots.find(s=>s.id===Number($('seqBoardShot').value));}
function seqBoardSync(){
 const valid=!!seqState&&!seqState.media_error&&!seqBusy&&!studio.busy,current=valid&&seqBoardCurrent(),shot=seqBoardShot();
 $('seqBoardLoad').disabled=!valid;
 $('seqBoardSave').disabled=!current||!seqPlanCurrent();
 $('seqBoardExport').disabled=!current;
 $('seqBoardArchive').disabled=!current||!seqBoard?.data.board.revision;
 if(seqBoard&&!seqBoardCurrent())$('seqBoardStatus').textContent='Sequence changed. Load the board again.';
 $('seqBoardBody').hidden=!seqBoardCurrent();
 for(const k of ['seqBoardConceptSave','seqBoardRefAdd','seqBoardConcept','seqBoardName','seqBoardKind','seqBoardAsset','seqBoardOffset','seqBoardShot'])$(k).disabled=!current;
 for(const k of ['seqBoardAssign','seqBoardTakeAdd'])$(k).disabled=!current||!shot;
 $('seqBoardPlace').disabled=!current||!shot?.selected||!!seqBoard?.data.review.issues.length;
 const direction=seqBoard?.data.review.direction;
 $('seqBoardAccept').disabled=!current||!direction?.suggestions?.length||!!seqBoard?.data.review.issues.length;
 $('seqBoardAssemble').disabled=!current||!direction?.shots.some(s=>s.status==='selected')||!!seqBoard?.data.review.issues.length;
 seqBlenderSync(current,shot);seqComfySync(current,shot);seqPortraitSync(current,shot);seqEmblemSync(current,shot);seqScoutSync(current,shot);seqCompareSync(current,shot);seqCampaignSync(current);
}
function seqBoardRender(){
 const {board,review}=seqBoard.data;
 $('seqBoardConcept').value=board.concept;
 const opts=$('seqBoardAsset'),old=opts.value;opts.replaceChildren(...seqAssets.filter(a=>a.has_video).map(a=>new Option(a.id,a.id)));if([...opts.options].some(o=>o.value===old))opts.value=old;
 const picker=$('seqBoardShot'),prev=picker.value;picker.replaceChildren(...board.shots.map(s=>new Option('Shot '+s.id+' · '+seqSecs(s.start+(board.soundtrack?.at||0))+'–'+seqSecs(s.end+(board.soundtrack?.at||0))+'s · '+s.framing,String(s.id))));if([...picker.options].some(o=>o.value===prev))picker.value=prev;
 const refs=$('seqBoardRefs');refs.replaceChildren();
 $('seqBoardImage').hidden=true;$('seqBoardImage').removeAttribute('src');
 for(const r of board.references){const row=document.createElement('div');row.className='board-ref';const t=document.createElement('span');t.textContent=r.kind+' · '+r.name+' · '+r.asset+' @ '+seqSecs(r.offset)+'s';const b=document.createElement('button');b.type='button';b.className='ghost-btn';b.textContent='View frame';b.disabled=review.stale_references.includes(r.id);b.onclick=()=>{if(!seqBoardCurrent()||seqBusy)return;const img=$('seqBoardImage');img.src='/api/projects/'+studio.id+'/sequence/production-board/reference/'+encodeURIComponent(r.id);img.hidden=false;};row.append(t,b);refs.append(row);}
 $('seqBoardStatus').textContent='Board revision '+board.revision+' · '+review.shot_count+' shots · '+review.selected_count+' selected · '+board.references.length+' references'+(review.issues.length?' · '+review.issues.join('; '):'');
 const d=review.direction;if(d?.shots.length)$('seqBoardStatus').textContent+=' · Direction: '+d.suggested+' suggested, '+d.unresolved+' unresolved, '+d.protected+' protected · '+d.missing_character+' without character refs, '+d.missing_location+' without location refs'+(d.selected_reuse.length?' · Selected footage reuse: '+d.selected_reuse.length+' pair(s)':'')+(d.optimization?' · '+(d.optimization.optimal?'Objective proven':'Bounded search')+' · '+seqSecs(d.optimization.covered_frames)+'s proposed':'');
 seqBoardRenderShot();
}
function seqBoardRenderShot(){
 const shot=seqBoardShot(),assign=$('seqBoardAssignments'),takes=$('seqBoardTakes');assign.replaceChildren();takes.replaceChildren();seqBlenderClear();seqComfyClear();seqPortraitClear();seqEmblemClear();seqScoutClear();seqCompareClear();
 if(!shot){seqBoardSync();return;}
 const direction=seqBoard.data.review.direction?.shots.find(s=>s.shot===shot.id);if(direction){const hint=document.createElement('p');hint.className='board-direction-evidence';hint.textContent='Direction: '+direction.status+(direction.take===null?'':' · Take '+direction.take)+' · '+direction.reason+' · '+direction.reference_count+' current references. Advisory only; identity not verified.';takes.append(hint);}
 for(const r of seqBoard.data.board.references){const label=document.createElement('label'),box=document.createElement('input');box.type='checkbox';box.value=r.id;box.checked=shot.references.includes(r.id);label.append(box,document.createTextNode(' '+r.name));assign.append(label);}
 for(const t of [...shot.takes].sort((a,b)=>(b.quality??-1)-(a.quality??-1)||a.id-b.id)){
 const row=document.createElement('div');row.className='board-ref';const span=document.createElement('span');span.textContent='Take '+t.id+' · '+t.asset+' · '+(t.quality==null?'No qualifying measured window':'Quality '+t.quality.toFixed(2))+(shot.selected===t.id?' · Selected':'');const btn=document.createElement('button');btn.type='button';btn.className='ghost-btn';btn.textContent='Select take';btn.disabled=t.quality==null||shot.selected===t.id||seqBoard.data.review.stale_takes.some(x=>x[0]===shot.id&&x[1]===t.id);btn.onclick=()=>seqBoardRequest({op:'select',shot:shot.id,take:t.id});row.append(span,btn);const generated=seqAssets.find(a=>a.id===t.asset&&(a.blender_take||a.comfy_take||a.talkinghead_take||a.emblem_take));if(generated){const provider=generated.emblem_take?'emblem':generated.talkinghead_take?'talkinghead':generated.comfy_take?'comfy':'blender',video=generated.emblem_take?'seqEmblemVideo':generated.talkinghead_take?'seqPortraitVideo':generated.comfy_take?'seqComfyVideo':'seqBlenderVideo',show=generated.emblem_take?seqEmblemShow:generated.talkinghead_take?seqPortraitShow:generated.comfy_take?seqComfyShow:seqBlenderShow;const view=document.createElement('button');view.type='button';view.className='ghost-btn';view.textContent='Preview';view.onclick=()=>{if(seqBoardCurrent()&&!seqBusy){$(video).closest('details').open=true;show('/api/projects/'+studio.id+'/sequence/'+provider+'-media/'+encodeURIComponent(t.asset));}};row.append(view);}takes.append(row);}
 seqBoardSync();
}
async function seqBoardRequest(command=null){
 if(!seqState||seqBusy||studio.busy||seqState.media_error||(command&&!seqBoardCurrent()))return;
 const id=studio.id,epoch=seqEpoch,revision=seqState.revision,url='/api/projects/'+id+'/sequence/production-board';
 seqBusy=true;seqDraw();$('seqBoardStatus').textContent=command?.op==='take'?'Measuring decoded take…':'Working with production board…';
 try{
 const data=command?await post(url,{revision,board_revision:seqBoard.data.board.revision,command}):await api(url);
 if(id!==studio.id||epoch!==seqEpoch||revision!==seqState?.revision)return;
 if(data.sequence){seqState=data.sequence;seqStopEdit();$('seqOutput').replaceChildren();}
 else if(data.sequence_revision!==revision)throw Error('Sequence changed; refresh before loading board');
 seqBoard={id,epoch,revision:seqState.revision,data};seqBoardRender();
 }catch(e){if(id===studio.id&&epoch===seqEpoch)$('seqBoardStatus').textContent=e.message||String(e);}
 finally{seqBusy=false;if(id===studio.id&&epoch===seqEpoch)seqDraw();}
}
on('seqBoardLoad','click',()=>seqBoardRequest());
on('seqBoardSave','click',()=>{if(!seqPlanCurrent())return;const p=seqProductionPlan.data;seqBoardRequest({op:'save_plan',layer:p.layer,style:p.style,shots:p.shots.map(({start,end,framing,motion})=>({start,end,framing,motion}))});});
on('seqBoardExport','click',()=>{if(!seqBoardCurrent()||seqBusy)return;const url=URL.createObjectURL(new Blob([JSON.stringify(seqBoard.data.board,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='skell-production-board.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
on('seqBoardArchive','click',()=>{if(!seqBoardCurrent()||seqBusy)return;if(confirm('Archive the current production board and start a new one? Timeline and media stay unchanged.'))seqBoardRequest({op:'archive'});});
on('seqBoardConceptSave','click',()=>seqBoardRequest({op:'concept',text:$('seqBoardConcept').value}));
on('seqBoardRefAdd','click',()=>seqBoardRequest({op:'reference',id:'ref-'+crypto.randomUUID().replaceAll('-',''),kind:$('seqBoardKind').value,name:$('seqBoardName').value,asset:$('seqBoardAsset').value,frame:seqFrame('seqBoardOffset')}));
on('seqBoardShot','change',seqBoardRenderShot);
on('seqBoardAssign','click',()=>{const s=seqBoardShot();if(s)seqBoardRequest({op:'assign',shot:s.id,references:[...$('seqBoardAssignments').querySelectorAll('input:checked')].map(x=>x.value)});});
on('seqBoardTakeAdd','click',()=>{const s=seqBoardShot();if(s)seqBoardRequest({op:'take',shot:s.id,asset:$('seqBoardAsset').value,offset:seqFrame('seqBoardOffset')});});
on('seqBoardPlace','click',()=>{const s=seqBoardShot();if(s)seqBoardRequest({op:'place',shots:[s.id]});});
on('seqBoardAccept','click',()=>{if(!seqBoardCurrent()||seqBusy)return;const suggestions=seqBoard.data.review.direction?.suggestions||[];if(suggestions.length&&confirm('Accept '+suggestions.length+' measured suggestions? Existing selections stay unchanged. Review appearance before export.'))seqBoardRequest({op:'accept_suggestions',suggestions});});
on('seqBoardAssemble','click',()=>{if(!seqBoardCurrent()||seqBusy)return;const rows=seqBoard.data.review.direction?.shots||[],eligible=rows.filter(s=>s.status==='selected'),shots=eligible.map(s=>s.shot),warning=eligible.some(s=>s.reference_status==='mismatch')?' Some selected takes have changed reference assignments. Review appearance before proceeding.':'';if(shots.length&&confirm('Assemble '+shots.length+' selected shots into untouched base picture? '+(rows.length-shots.length)+' other shots remain unchanged. Original audio and independent layers stay unchanged. Undo is available.'+warning))seqBoardRequest({op:'assemble',shots});});
function seqCameraPreset(mode){const start=seqFrame('seqOffset'),end=start+seqFrame('seqLength')-1;if(start<0||end<=start){$('seqStatus').textContent='Choose a visual clip of at least two frames.';return;}const a={frame:start,zoom:mode==='pull'||mode==='slide'?1.20:1,x:mode==='slide'?.42:.5,y:.5,ease:'smooth'},b={frame:end,zoom:mode==='pull'?1:1.20,x:mode==='slide'?.58:.5,y:.5,ease:'smooth'};$('seqCamKeys').value=JSON.stringify([a,b]);}
on('seqCueReview','click',seqCueReview);on('seqCamPush','click',()=>seqCameraPreset('push'));on('seqCamPull','click',()=>seqCameraPreset('pull'));on('seqCamSlide','click',()=>seqCameraPreset('slide'));on('seqCamClear','click',()=>{$('seqCamKeys').value='';});
on('seqFootageUpload','click',seqUploadFootage);on('seqMusicUpload','click',seqUploadMusic);on('seqCut','change',seqCutChange);on('seqRefresh','click',seqLoad);on('seqUndo','click',()=>seqMutate({op:'undo'}));on('seqRedo','click',()=>seqMutate({op:'redo'}));on('seqReset','click',()=>{if(confirm('Reset saved sequence to original? Undo remains available.'))seqMutate({op:'reset'});});on('seqSetBase','click',seqPreviewRipple);on('seqKind','change',seqAssetChoices);on('seqEditorialMode','change',()=>{if(Object.hasOwn(seqEvolutionLabels,$('seqEditorialMode').value)&&!seqEditId)['seqEditorialX','seqEditorialY','seqEditorialW','seqEditorialH'].forEach((id,i)=>$(id).value=[0,0,1,1][i]);seqEditorialModeChange();});on('seqCancelEdit','click',seqStopEdit);on('seqPut','click',()=>{const kind=$('seqKind').value,fade=seqFrame('seqFade'),x={id:seqEditId||'clip-'+crypto.randomUUID().replaceAll('-',''),kind,at:seqFrame('seqAt'),length:seqFrame('seqLength'),offset:seqFrame('seqOffset'),asset:$('seqAsset').value,effect:$('seqAsset').value,fade:0,fade_in:fade,fade_out:seqFrame('seqFadeOut'),gain:Number($('seqGain').value),duck:$('seqDuck').checked};if(kind==='tracked'){const format=$('seqFormat').value;Object.assign(x,{region:['seqTrackX','seqTrackY','seqTrackW','seqTrackH'].map(id=>Number($(id).value)),style:$('seqTrackStyle').value,mode:$('seqTrackMode').value,text:$('seqTrackText').value,aspect:['720p','1080p','2160p'].includes(format)?'landscape':format});}if(kind==='editorial'&&Object.hasOwn(seqEvolutionLabels,$('seqEditorialMode').value))Object.assign(x,{strength:Number($('seqEvolutionStrength').value),heading:$('seqEvolutionHeading').value,seed:Number($('seqEvolutionSeed').value),subject:$('seqEvolutionSubject').checked});if(kind==='editorial')Object.assign(x,{mode:$('seqEditorialMode').value,delay_frames:Number($('seqEditorialDelay').value),shift:Number($('seqEditorialShift').value),opacity:Number($('seqEditorialOpacity').value),pulse:$('seqEditorialPulse').checked,refine_matte:$('seqEditorialRefine').checked,region:['seqEditorialX','seqEditorialY','seqEditorialW','seqEditorialH'].map(id=>Number($(id).value))});try{if(kind==='visual'&&$('seqCamKeys').value.trim())x.camera=JSON.parse($('seqCamKeys').value);if(kind==='visual'&&$('seqFxKeys').value.trim())x.effects=JSON.parse($('seqFxKeys').value);if(kind==='title')x.title={text:$('seqTitleText').value,x:Number($('seqTitleX').value),y:Number($('seqTitleY').value),size:Number($('seqTitleSize').value),color:$('seqTitleColor').value,style:$('seqTitleStyle').value};}catch(e){$('seqStatus').textContent='Invalid camera or picture finishing key JSON.';return;}seqMutate({op:'put',layer:x});});on('seqSetTransition','click',()=>seqMutate({op:'transition',at:Number($('seqCut').value),kind:$('seqTransition').value,half:seqFrame('seqHalf')}));on('seqSuggest','click',()=>seqSuggest('direct'));on('seqFilm','click',()=>seqSuggest('film'));on('seqSemantic','click',()=>seqSuggest('semantic'));on('seqDocumentary','click',()=>seqSuggest('documentary'));on('seqRender','click',seqRender);
if($('seqParticipantPanel')&&window.SkellySceneEditor)scenePanelController=window.SkellySceneEditor($('seqParticipantPanel'),{context:()=>({id:studio.id,busy:studio.busy||seqBusy}),api,post,runJob,showStatus,stageShot:seqStageShot,stageLive:seqStageLive});
on('sequencePanel','toggle',()=>{if($('sequencePanel').open&&!seqState)seqLoad();});

on('autoEditRun', 'click', runAutoEdit);
on('aeDetectModels','click',detectEditModels);
on('aeSuggest','click',previewVideoInstruction);
on('aeApplySuggestion','click',applyVideoSuggestion);
on('aeInstruction','input',clearSuggestion);
on('aeInstructionModel','change',clearSuggestion);
on('aePreset', 'change', pickPreset);
on('aePresetSave', 'click', savePreset);
on('aePresetDelete', 'click', deletePreset);
on('proofOpen', 'click', openProof);
on('proofApply', 'click', applyProof);
on('proofClose', 'click', () => $('proofModal').classList.add('hidden'));
on('autoVizBtn', 'click', runSongVisualizer);
on('makeBrand', 'click', openBrand);
on('brBrollPick', 'click', () => $('brBrollFile').click());
on('brBrollFile', 'change', (e) => { const f = e.target.files && e.target.files[0]; if (f) uploadBroll(f); e.target.value = ''; });
on('brandOpen', 'click', openBrand);
on('brandSave', 'click', saveBrand);
on('brandCancel', 'click', () => $('brandModal').classList.add('hidden'));
on('brLogoPick', 'click', () => $('brLogoFile').click());
on('brLogoFile', 'change', (e) => { const f = e.target.files && e.target.files[0]; if (f) uploadLogo(f); e.target.value = ''; });
on('brLogoClear', 'click', clearLogo);
for (const [kind] of ASSETS) {
  const slug = kind.toLowerCase();
  on('br' + kind + 'Pick', 'click', () => $('br' + kind + 'File').click());
  on('br' + kind + 'File', 'change', (e) => { const f = e.target.files && e.target.files[0]; if (f) uploadAsset(slug, f); e.target.value = ''; });
  on('br' + kind + 'Clear', 'click', () => clearAsset(slug));
}
on('watchStart', 'click', startWatch);
on('watchStop', 'click', stopWatch);
on('clipRender', 'click', renderClips);
document.addEventListener('keydown', (e) => { const s = $('clipStudio'); if (e.key === 'Escape' && s && !s.classList.contains('hidden')) closeStudio(); });

window.SkellyClips = { open: openStudio, close: closeStudio };
window.SkellyUI = { api, send, post, el, runJob, showStatus, copyButton, toast, clock, stageText };
})();
