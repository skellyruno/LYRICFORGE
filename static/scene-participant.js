/* Independent shot composer with an explicit opt-in live sequence edit. */
(() => {
'use strict';
window.SkellySceneEditor = function(root, {context, api, post, runJob, showStatus, stageShot, stageLive}) {
    const $ = name => root.querySelector('[data-scene="'+name+'"]');
    const fields=['start','frames','x','y','end_x','end_y','height','anchor_x','anchor_y','light','shadow','camera','track_x','track_y','track_w','track_h','columns','rows','contact','exposure'];
    let state=null, project=null, busy=false, epoch=0, reference=null, regionCorner=null, liveEdit=null;
    function status(s){$('status').textContent=s;}
    function url(s=''){return '/api/projects/'+encodeURIComponent(project)+'/scene-shot'+s;}
    function current(t,id){return t===epoch&&id===project&&context().id===id;}
    function sync(){
        const ready=!!state&&!busy&&!context().busy;
        for(const k of ['upload','reference','save','undo','redo','preview','export','snap',...fields,'asset','file','target','quality'])$(k).disabled=!ready;
        $('refresh').disabled=busy||!context().id||context().busy;
        const tracked=Number($('camera').value)!==0;for(const k of ['track_x','track_y','track_w','track_h'])$(k).disabled=!ready||!tracked;
        $('camera-values').hidden=!tracked; $('surface-hint').hidden=Number($('camera').value)!==2; $('tracking-hint').hidden=Number($('camera').value)!==1; $('target').querySelector('option[value=region]').disabled=!tracked; if(!tracked&&$('target').value==='region'){$('target').value='first';regionCorner=null;}
        $('save').disabled=!ready||!$('asset').value;
        $('undo').disabled=!ready||!state?.can_undo;$('redo').disabled=!ready||!state?.can_redo;
        $('preview').disabled=$('export').disabled=!ready||!state?.scene||dirty()||!!liveEdit;
        if(liveEdit){for(const k of ['save','undo','redo'])$(k).disabled=true;}
        const animated=Number($('columns').value)*Number($('rows').value)>1;
        $('frames').max=animated?120:288;
        $('contact').disabled=!ready||!animated;
        if(!animated)$('contact').value='0';
        $('live').disabled=!ready||!stageLive||!$('asset').value;
        $('live').textContent=liveEdit?'Update live layer':'Add live layer';
        $('cancel-live').hidden=!liveEdit;$('cancel-live').disabled=!ready;
    }
    function draft(){const s={asset:$('asset').value};for(const k of fields)s[k]=['camera','contact','exposure'].includes(k)?Number($(k).value):$(k).valueAsNumber;return s;}
    function dirty(){const s=state?.scene;if(!s)return true;const d=draft();return Object.keys(d).some(k=>d[k]!==s[k]);}
    function markers(){
        for(const [k,x,y] of [['first','x','y'],['last','end_x','end_y'],['depth','anchor_x','anchor_y']]){
            const m=$(k);m.style.left=(100*Number($(x).value))+'%';m.style.top=(100*Number($(y).value))+'%';
        }
        const box=$('track-box');box.hidden=Number($('camera').value)===0;
        for(const [k,v] of [['left','track_x'],['top','track_y'],['width','track_w'],['height','track_h']])box.style[k]=100*Number($(v).value)+'%';
    }
    function clearReference(){root.classList.remove('scene-has-reference');reference=null;regionCorner=null;$('picture').hidden=true;$('image').removeAttribute('src');}
    function clearOutput(){$('output').replaceChildren();}
    function apply(s){
        state=s;const v=s.scene||s.defaults;
        $('asset').replaceChildren(new Option('Choose artwork',''),...s.assets.map((a,i)=>new Option('Artwork '+(i+1)+' · '+a.slice(0,8),a)));
        $('asset').value=v.asset||s.assets[0]||'';
        for(const k of fields)$(k).value=v[k];
        $('start').max=Math.max(0,s.duration-.25);markers();if(reference!==Number($('start').value))clearReference();clearOutput();
        status('Scene revision '+s.revision+' · '+(s.scene?'saved':'not saved')+' · source '+s.duration.toFixed(2)+'s');sync();
    }
    async function action(fn){
        if(busy||!project||context().busy)return;
        const t=epoch,id=project;busy=true;sync();
        try{await fn(t,id);}catch(e){if(current(t,id))status(e.message);}finally{if(current(t,id)){busy=false;sync();}}
    }
    function reset(){epoch++;state=null;project=null;busy=false;liveEdit=null;$('file').value='';$('asset').replaceChildren();clearReference();clearOutput();status('Open a project to start.');sync();}
    async function load(){
        const id=context().id;if(!id){reset();return;}if(context().busy||busy)return;
        reset();project=id;await action(async(t,p)=>{status('Loading saved shot…');const s=await api(url());if(current(t,p))apply(s);});
    }
    $('refresh').onclick=load;
    $('snap').onclick=()=>{
        const value=$('start').valueAsNumber;if(!Number.isFinite(value))return;
        $('start').value=(Math.round(value*30)/30).toFixed(8);
        clearReference();clearOutput();sync();status('Source in snapped to nearest 30 fps timeline frame. Review placement before saving.');
    };
    $('cancel-live').onclick=load;
    $('live').onclick=()=>action(async(t,id)=>{
        const saved=await stageLive(draft(),liveEdit);
        if(!current(t,id))return;
        liveEdit={id:saved.id,revision:saved.revision};
        clearOutput();status('Live layer saved to timeline. Use sequence render to preview its effect, or edit placement and update.');
    });
    async function editLive(layer,revision){
        if(busy||context().busy)return;
        await load();
        if(!state||project!==context().id||!state.assets.includes(layer.scene.asset)){status('Live artwork unavailable. Reload the project.');return;}
        root.open=true;liveEdit={id:layer.id,revision};$('asset').value=layer.scene.asset;
        for(const k of fields)$(k).value=layer.scene[k]??state.defaults[k];
        clearReference();clearOutput();markers();sync();status('Editing live timeline layer · Update live layer to commit; separate shot unchanged.');
        $('live').scrollIntoView({block:'nearest'});
    }
    $('upload').onclick=()=>action(async(t,id)=>{
        const pending=draft(),revision=state.revision;const file=$('file').files[0];if(!file)throw Error('Choose a transparent PNG.');
        const form=new FormData();form.append('file',file);const r=await api(url('/asset'),{method:'POST',body:form});if(!current(t,id))return;
        const s=await api(url());if(!current(t,id))return;apply(s);if(s.revision===revision)for(const k of fields)$(k).value=Number.isFinite(pending[k])?pending[k]:s.defaults[k];$('asset').value=r.asset;markers();$('file').value='';status('Artwork imported. Set placement and save.');
    });
    $('reference').onclick=()=>action(async(t,id)=>{
        const start=Number($('start').value),r=await post(url('/reference'),{start});if(!current(t,id)||start!==Number($('start').value))return;
        reference=start;$('image').src='data:image/jpeg;base64,'+r.image;$('picture').hidden=false;root.classList.add('scene-has-reference');markers();status('Select a marker, then click on the source frame.');
    });
    $('picture').onclick=e=>{
        if(busy||reference===null)return;const rect=$('image').getBoundingClientRect();if(!rect.width||!rect.height)return;
        const clamp=v=>Math.max(.01,Math.min(.99,v)).toFixed(3);
        if($('target').value==='region'){
            const p=[Number(clamp((e.clientX-rect.left)/rect.width)),Number(clamp((e.clientY-rect.top)/rect.height))];
            if(!regionCorner){regionCorner=p;status('Choose the opposite corner of the surface region.');return;}
            const q=regionCorner;regionCorner=null;const x=Math.min(p[0],q[0]),y=Math.min(p[1],q[1]),w=Math.abs(p[0]-q[0]),h=Math.abs(p[1]-q[1]);
            if(w<.1||h<.1){status('Region must be at least 10% wide and tall. Select two corners again.');return;}
            for(const [k,v] of [['track_x',x],['track_y',y],['track_w',w],['track_h',h]])$(k).value=v.toFixed(3);markers();clearOutput();sync();status('Surface region selected. Save to render.');return;
        }
        const [x,y]=({first:['x','y'],last:['end_x','end_y'],depth:['anchor_x','anchor_y']})[$('target').value];
        $(x).value=clamp((e.clientX-rect.left)/rect.width);$(y).value=clamp((e.clientY-rect.top)/rect.height);markers();clearOutput();sync();status('Placement changed. Save to render.');
    };
    $('target').addEventListener('change',()=>{regionCorner=null;if($('target').value==='region')status('Click two opposite corners of the surface region.');});
    for(const k of ['save','undo','redo'])$(k).onclick=()=>action(async(t,id)=>{
        const body={revision:state.revision,op:k};if(k==='save')body.scene=draft();const s=await post(url('/edit'),body);if(current(t,id))apply(s);
    });
    for(const k of ['preview','export'])$(k).onclick=()=>action(async(t,id)=>{
        if(dirty())throw Error('Save your placement first.');const quality=k==='preview'?'preview':$('quality').value;
        status('Rendering '+quality+' · optional local depth model required…');clearOutput();const r=await post(url('/render'),{revision:state.revision,quality});
        const j=await runJob(r.job_id,job=>{if(current(t,id))showStatus($('status'),job);});
        if(!current(t,id))return;const o=j.outputs;if(o.revision!==state.revision)return;
        const video=document.createElement('video');video.controls=true;video.preload='metadata';video.src=o.video;video.style.cssText='width:100%;max-height:360px';
        const link=document.createElement('a');link.href=o.video;link.download='SkellyMotion-Scene.mp4';link.textContent='Download '+quality+' shot';$('output').append(video,link);status('Rendered '+o.report.frames+' frames · '+quality+' · original recording unchanged.'+(o.report.shots?.some(s=>s.stationary_surface)?' · stationary-surface depth (not dynamic occlusion).':''));
        if(o.sequence_clip&&stageShot){const use=document.createElement('button');use.type='button';use.className='ghost-btn';use.textContent='Use in timeline';use.onclick=()=>action(async(t,p)=>{await stageShot(o.sequence_clip);if(current(t,p))status('Clip selected in the picture track. Choose its timeline start and click Add layer.');});$('output').append(document.createTextNode(' '),use);}
    });
    for(const k of [...fields,'asset'])$(k).addEventListener('input',()=>{if(k==='start')clearReference();markers();clearOutput();sync();if(state)status('Unsaved placement.');});
    root.addEventListener('toggle',()=>{if(root.open&&context().id!==project)load();});
    reset();return {reset,load,sync,editLive,ensure:()=>{if(root.open&&context().id!==project)load();}};
};
})();
