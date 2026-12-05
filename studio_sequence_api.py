"""Project-scoped persistent sequence endpoints; reuses the app's job lifecycle."""
from pathlib import Path
import re,time,os,tempfile,uuid,shutil,json,base64,subprocess,hashlib
from fastapi import APIRouter,HTTPException,UploadFile,File,Form
from fastapi.responses import FileResponse,Response
from pydantic import BaseModel,Field
import studio_sequence as seq
import studio_tracked_graphic as tracked
import studio_sequence_documentary as documentary
from studio_mv_sequence_assets import assets as scene_assets
from studio_mv_live_participant import artworks as participant_artworks
import studio_sequence_creative as creative
import studio_sequence_render as renderer
import studio_timeline as tl
import studio_edit as edit
from studio_timeline_api import FORMATS
import studio_scene_kit as scene_kit
import studio_scene_assets as cinematic_assets
import studio_stage_scene as stage_scene
import studio_cinematic_board as board
import studio_blender_takes as blender
import studio_export_bundle as export_bundle
from studio_media_probe import cached_probe
import studio_comfy_takes as comfy
import studio_generation_campaign as generation
import studio_portrait_performance as portrait
import studio_emblem_takes as emblem
SEQUENCE_FORMATS={**FORMATS,'2160p':(3840,2160)}

class Mutation(BaseModel):
    revision:int=Field(ge=0)
    action:dict
class TrackingFrame(BaseModel):
    revision:int=Field(ge=0,strict=True)
    at:int=Field(ge=0,strict=True)
    discover:str=Field(default='manual',pattern=r'^(manual|performer|moving|surface|pose|hand)$')
    length:int=Field(default=30,ge=6,le=900,strict=True)
    format:str=Field(default='720p',pattern=r'^(720p|1080p|portrait|square)$')
class Request(BaseModel):
    revision:int=Field(ge=0)
    instruction:str=Field(default='',max_length=500)
    model:str=Field(default='',max_length=120)
    mode:str=Field(default='direct',pattern=r'^(direct|film|semantic|documentary)$')
    review_picture:bool=False
    deep_review:bool=False
    caption_style:str=Field(default='off',pattern=r'^(off|subtitles|word-highlight)$')
    caption_words:list[dict]=Field(default_factory=list,max_length=10000)
    encoder:str=Field(default='auto',pattern=r'^(auto|cpu|gpu)$')
    format:str=Field(default='720p',pattern=r'^(720p|1080p|2160p|portrait|square)$')

class VocalReviewRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    music_layer:str=Field(min_length=1,max_length=40)
    lyrics:str=Field(default='',max_length=20000)

class BasePreviewRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    at:int=Field(ge=0,le=54000,strict=True)
    format:str=Field(default='720p',pattern=r'^(720p|1080p|2160p|portrait|square)$')

class ScoutRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    shot:int=Field(ge=1,le=1000,strict=True)
    query:str=Field(default='',max_length=160)

class ScoutFrameRequest(ScoutRequest):
    asset:str=Field(min_length=1,max_length=64)
    offset:int=Field(ge=0,le=2592000,strict=True)
    version:str=Field(pattern=r'^[a-f0-9]{64}$')

class BlenderTakeRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    shot:int=Field(ge=1,le=1000,strict=True)
    template:str=Field(pattern=r'^[a-z0-9][a-z0-9_-]{0,39}$')
    format:str=Field(default='preview',pattern=r'^(preview|720p|1080p)
    variant:int=Field(default=1,ge=1,le=3,strict=True)

class ComfyTakeRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    shot:int=Field(ge=1,le=1000,strict=True)
    template:str=Field(pattern=r'^[a-z0-9][a-z0-9_-]{0,39}$')
    prompt:str=Field(min_length=1,max_length=600)
    seed:int=Field(default=0,ge=0,le=999999999,strict=True)

class EmblemTakeRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    shot:int=Field(ge=1,le=1000,strict=True)
    format:str=Field(default='preview',pattern=r'^(preview|720p|1080p)$')
    motion:str=Field(default='orbit',pattern=r'^(orbit|locked|push)$')
    finish:str=Field(default='transform',pattern=r'^(steel|crimson|transform)$')

class PortraitTakeRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    shot:int=Field(ge=1,le=1000,strict=True)
    reference:str=Field(pattern=r'^[a-z0-9_-]{1,40}$')
    audio_layer:str=Field(min_length=1,max_length=40)
    layout:str=Field(default='landscape',pattern=r'^(landscape|portrait|square)$')
    emotion:str=Field(default='neutral',pattern=r'^(neutral|happy|sad|angry|fear|surprise|disgust|contempt)$')
    head_motion:float=Field(default=1.,ge=0,le=2,strict=True)
    gestures:bool=Field(default=False,strict=True)

class GenerationCampaignRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    direction:str=Field(min_length=1,max_length=600)
    seed:int=Field(default=0,ge=0,le=999999999,strict=True)
    limit:int=Field(default=4,ge=1,le=6,strict=True)
    recipe_id:str=Field(default='',pattern=r'^(?:[a-z0-9][a-z0-9_-]{0,39})?$')
    creative_profile:str=Field(default='standard',pattern=r'^(standard|rural_horror)$')
    plan_id:str=Field(default='',pattern=r'^(?:[a-f0-9]{64})?$')

class ProductionBoardRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    command:dict

class StemSyncRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    mix_layer:str=Field(min_length=1,max_length=40)
    cameras:list[str]=Field(min_length=1,max_length=6)

class StemPlanRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    mix_layer:str=Field(min_length=1,max_length=40)
    pairs:list[dict]=Field(min_length=2,max_length=6)
    min_beats:int=Field(default=4,ge=1,le=16,strict=True)
    sync_versions:dict[str,str]=Field(default_factory=dict,max_length=7)

class ProductionPlanRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    music_layer:str=Field(min_length=1,max_length=40)
    style:str=Field(default='narrative',pattern=r'^(performance|narrative|abstract)$')
    lyrics:list[dict]=Field(default_factory=list,max_length=1000)
    lrc:str=Field(default='',max_length=80000)
    finish:bool=False

class ScenePreviewRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    scene:dict
    frame:int=Field(ge=0,le=1799,strict=True)
    quality:str=Field(default='fast',pattern=r'^(fast|detail)$')

class SceneRenderRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    scene:dict
    format:str=Field(default='preview',pattern=r'^(preview|720p|1080p|2160p)$')

class DirectedSceneRequest(SceneRenderRequest):
    music_layer:str=Field(min_length=1,max_length=40,pattern=r'^[a-z0-9_-]+$')
    at:int=Field(ge=0,le=54000,strict=True)

class CinematicTrackRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    scene:dict
    music_layer:str=Field(default='',max_length=40)
    at:int=Field(default=0,ge=0,le=54000,strict=True)
    channels:list[str]=Field(default_factory=lambda:['motion'],min_length=1,max_length=6)
    radius:int=Field(default=6,ge=0,le=12,strict=True)

def build_router(*,project_dir,read_project,broll_library,brand_asset,probe_media,register_job,executor,jobs,job_lock,fail_job,check_cancel,sanitize_settings,recognize_audio=None):
    router=APIRouter(prefix='/api/projects/{pid}/sequence')
    inspect_media=cached_probe(probe_media)
    def context(pid):
        data=read_project(pid);root=project_dir(pid)
        if data.get('kind')!='clip_source' or data.get('status')!='ready':raise HTTPException(409,'Finish recording analysis first')
        source=root/data['source_file']
        if source.resolve().parent!=root.resolve():raise ValueError('Invalid source path')
        def asset(path,keys=(),music=False):
            path=Path(path)
            if not path.is_file() or path.is_symlink():raise ValueError('Missing media')
            info=inspect_media(path)
            if not info.get('has_audio') and not info.get('has_video'):raise ValueError('Unreadable media')
            return {'path':path,'duration':float(info['duration']),'has_audio':bool(info.get('has_audio')),'has_video':bool(info.get('has_video')),'music':music,'keywords':list(keys)}
        assets={'source':asset(source)}
        for item in broll_library():
            k=item['name'];keys=item.get('keywords') or []
            if k in ('source','brand-music') or not re.fullmatch('[a-z0-9][a-z0-9_-]{0,39}',k):continue
            try:assets[k]=asset(item['path'],keys,any(v.casefold() in ('music','soundtrack','score','instrumental') for v in keys))
            except (ValueError,OSError,RuntimeError):continue
        assets.update({k:v for k,v in documentary.assets(root).items() if k not in assets})
        assets.update({k:v for k,v in scene_assets(root).items() if k not in assets})
        for key,value in cinematic_assets.assets(root).items():
            if key in assets:raise ValueError('Cinematic scene asset ID collision')
            assets[key]=value
        for provider in ('blender','comfy','talkinghead','emblem'):
            for key,value in blender.assets(root,provider=provider).items():
                if key in assets:raise ValueError('Generated take asset ID collision')
                assets[key]=value
        assets.update({k:v for k,v in participant_artworks(root).items() if k not in assets})
        folder=root/'sequence-music'
        if folder.is_dir() and not folder.is_symlink():
            for track in sorted(folder.iterdir())[:8]:
                if re.fullmatch(r'music-[a-z0-9-]{1,30}\.(wav|mp3|m4a|aac|ogg|flac)',track.name) and track.is_file() and not track.is_symlink():
                    try:assets[track.stem]=asset(track,music=True)
                    except (ValueError,OSError,RuntimeError):continue
        track=brand_asset('music')
        if track:
            try:assets['brand-music']=asset(track,music=True)
            except (ValueError,OSError,RuntimeError):pass
        return root,data,assets,seq.Store(root,assets)
    def respond(fn):
        try:return fn()
        except (seq.Conflict,board.Conflict) as exc:raise HTTPException(409,str(exc)) from exc
        except (ValueError,OSError,RuntimeError,KeyError,TypeError,IndexError) as exc:raise HTTPException(422,str(exc)[:300]) from exc
    @router.get('')
    def get(pid:str):
        def f():
            _,_,a,store=context(pid);return {**store.get(),'scene_renderer_available':bool(scene_kit.configured_backend()),'stage_renderer_available':stage_scene.supported(scene_kit.configured_backend()),'blender_templates':blender.catalog(),'comfy_templates':comfy.catalog(),'talkinghead_configured':portrait.configured_port() is not None,'emblem_configured':emblem.configured() is not None,'vocal_review_available':recognize_audio is not None,'assets':[{**{k:v for k,v in x.items() if k!='path'},'id':k} for k,x in a.items()]}
        return respond(f)
    @router.get('/comfy-preflight/{template}')
    def comfy_preflight(pid:str,template:str):
        def f():
            context(pid)
            return comfy.check_runtime(template)
        return respond(f)
    @router.post('/cinematic-tracks/compile')
    def cinematic_tracks_compile(pid:str,body:CinematicTrackRequest):
        def f():
            import studio_cinematic_tracks as curves
            _,_,_,store=context(pid);store.snapshot(body.revision)
            scene_kit.validate(body.scene)
            if body.scene['schema'] in (3,4):raise ValueError('Use the native stage/character renderer')
            scene=curves.from_legacy(body.scene) if body.scene.get('schema')==1 else curves.validate(body.scene)
            result={'scene':scene,'fields':list(curves.FIELDS),'samples':curves.samples(scene),'revision':body.revision}
            store.snapshot(body.revision)
            return result
        return respond(f)
    @router.post('/cinematic-tracks/review')
    def cinematic_tracks_review(pid:str,body:CinematicTrackRequest):
        def f():
            from studio_cinematic_track_review import review
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            scene_kit.validate(body.scene)
            if body.scene['schema'] in (3,4):raise ValueError('Use the native stage/character renderer')
            result=review(state,a,body.scene,body.music_layer,body.at,body.channels,body.radius)
            store.snapshot(body.revision)
            return {**result,'revision':body.revision}
        return respond(f)
    @router.get('/production-board')
    def production_board(pid:str):
        def f():
            root,_,a,store=context(pid);v=store.get();state=store.snapshot(v['revision'])
            saved=board.Store(root).get()
            return {'board':saved,'review':board.review(saved,state,a,direction=True),'sequence_revision':v['revision']}
        return respond(f)

    @router.post('/production-board')
    def production_board_edit(pid:str,body:ProductionBoardRequest):
        def f():
            root,_,a,store=context(pid);state=store.snapshot(body.revision);bs=board.Store(root)
            if body.command.get('op') in ('place','assemble'):
                with board.LOCK:
                    saved=bs.snapshot(body.board_revision)
                    action=board.assembly_action(saved,state,a,body.command['shots'],max_pieces=tl.MAX_PIECES) if body.command['op']=='assemble' else board.prepare(saved,state,a,body.command['shots'])
                    updated=store.mutate(body.revision,action)
                    return {'board':saved,'sequence':updated,'review':board.review(saved,updated['state'],a,direction=True)}
            if body.command.get('op')=='archive':saved=bs.archive(body.board_revision,guard=lambda:store.snapshot(body.revision))
            else:saved=bs.edit(body.board_revision,body.command,state,a,guard=lambda:store.snapshot(body.revision))
            return {'board':saved,'review':board.review(saved,state,a,direction=True),'sequence_revision':body.revision}
        return respond(f)

    @router.get('/production-board/archive/{revision}')
    def production_archive(pid:str,revision:int):
        def f():
            root,_,_,_=context(pid)
            if not 0<=revision<=2147483647:raise ValueError('Invalid archive revision')
            path=root/f'production-board-archive-{revision}.json'
            if path.is_symlink() or not path.is_file() or path.stat().st_size>board.LIMIT:raise ValueError('Archive unavailable')
            return FileResponse(path,media_type='application/json',filename=path.name)
        return respond(f)

    @router.get('/production-board/reference/{reference_id}')
    def production_reference(pid:str,reference_id:str):
        def f():
            root,_,a,_=context(pid);saved=board.Store(root).get()
            ref=next((r for r in saved['references'] if r['id']==reference_id),None)
            if ref is None:raise ValueError('Unknown reference')
            if board.asset_version(a,ref['asset'],ref['offset'],1)!=ref['version']:raise ValueError('Reference media changed')
            path=Path(a[ref['asset']]['path']).resolve()
            try:
                png=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',f"{ref['offset']/30:.9f}",'-i',str(path),'-frames:v','1','-an','-vf','scale=384:216:force_original_aspect_ratio=decrease','-threads','1','-f','image2pipe','-vcodec','png','-'],timeout=15)
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:raise ValueError('Cannot decode reference frame') from exc
            if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)>1000000:raise ValueError('Invalid reference picture')
            if board.asset_version(a,ref['asset'],ref['offset'],1)!=ref['version']:raise ValueError('Reference media changed during decode')
            return Response(png,media_type='image/png',headers={'Cache-Control':'no-store'})
        return respond(f)

    @router.post('/stem-sync')
    def stem_sync(pid:str,body:StemSyncRequest):
        def f():
            from studio_stem_autosync import suggest
            from studio_stem_direction import fingerprint
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='scratch_audio_alignment',progress=min(99,n))
                    result=suggest(state,a,body.mix_layer,body.cameras,cancel=lambda:check_cancel(job),progress=report)
                    check_cancel(job)
                    _,_,current,latest=context(pid);latest.snapshot(body.revision)
                    if fingerprint(current[result['mix_asset']])!=result['mix_version']:raise ValueError('Reference mix changed; synchronize again')
                    for row in result['results']:
                        if row['offset'] is not None and fingerprint(current[row['camera']])!=row['version']:raise ValueError('Camera changed; synchronize again')
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={**result,'revision':body.revision})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start scratch alignment') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/stem-plan')
    def stem_plan(pid:str,body:StemPlanRequest):
        def f():
            from studio_stem_direction import plan
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            result=plan(state,a,body.mix_layer,body.pairs,body.min_beats)
            if any(result['action']['versions'].get(k)!=v for k,v in body.sync_versions.items()):raise ValueError('Synchronized media changed; align again or enter manual offsets')
            seq.apply(state,result['action'],a)
            store.snapshot(body.revision)
            return {**result,'revision':body.revision}
        return respond(f)

    @router.post('/interchange')
    def interchange(pid:str,body:Request):
        def f():
            from studio_cinematic_interchange import export
            _,data,a,store=context(pid);state=store.snapshot(body.revision)
            w,h=SEQUENCE_FORMATS[body.format]
            result=export(state,a,width=w,height=h,name=str(data.get('title') or 'Skell Motion'))
            store.snapshot(body.revision)
            return {**result,'revision':body.revision}
        return respond(f)

    @router.post('/footage-scout')
    def footage_scout(pid:str,body:ScoutRequest):
        def f():
            from studio_cinematic_scout import scout
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            shot=board.shot_by_id(saved,body.shot)
            if not 24<=shot['end']-shot['start']<=180 or len(shot['takes'])>=8:raise ValueError('Choose a 0.8–6 second shot with an available take slot')
            issues=board.review(saved,state,a)['issues']
            if issues:raise ValueError('; '.join(issues))
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='footage_scout',progress=min(99,n))
                    result=scout(root,saved,state,a,body.shot,body.query,cancel=lambda:check_cancel(job),progress=report)
                    check_cancel(job)
                    _,_,current,latest=context(pid)
                    current_state=latest.snapshot(body.revision);current_board=bs.snapshot(body.board_revision)
                    issues=board.review(current_board,current_state,current)['issues']
                    if issues:raise ValueError('; '.join(issues))
                    for c in result['candidates']:
                        if board.asset_version(current,c['asset'],c['offset'],c['length'])!=c['version']:raise ValueError('Scout media changed; run another review')
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={**result,'revision':body.revision,'board_revision':body.board_revision})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start footage scout') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/footage-scout/frame')
    def footage_scout_frame(pid:str,body:ScoutFrameRequest):
        def f():
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(project_dir(pid));saved=bs.snapshot(body.board_revision)
            shot=board.shot_by_id(saved,body.shot);n=shot['end']-shot['start']
            if not 24<=n<=180 or board.asset_version(a,body.asset,body.offset,n)!=body.version:raise ValueError('Scout media changed; run another review')
            path=Path(a[body.asset]['path']).resolve()
            try:
                png=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',f"{(body.offset+n//2)/30:.9f}",'-i',str(path),'-frames:v','1','-an','-vf','scale=384:216:force_original_aspect_ratio=decrease','-threads','1','-f','image2pipe','-vcodec','png','-'],timeout=15)
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:raise ValueError('Cannot decode scout frame') from exc
            if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)>1000000:raise ValueError('Invalid scout picture')
            store.snapshot(body.revision);bs.snapshot(body.board_revision)
            if board.asset_version(a,body.asset,body.offset,n)!=body.version:raise ValueError('Scout media changed during preview')
            return {'image':'data:image/png;base64,'+base64.b64encode(png).decode('ascii')}
        return respond(f)

    @router.post('/generation-campaign')
    def generation_campaign(pid:str,body:GenerationCampaignRequest):
        def f():
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            review=board.review(saved,state,a,direction=True)
            plan=generation.plan(saved,body.revision,a,review,comfy.catalog(versions=True),
                                 direction=body.direction,seed=body.seed,limit=body.limit,recipe_id=body.recipe_id,creative_profile=body.creative_profile)
            if not body.plan_id:return plan
            if body.plan_id!=plan['plan_id']:raise board.Conflict('Campaign changed; review again')
            if not plan['jobs']:raise ValueError('No eligible generation jobs')
            claim_key=str(root.resolve());generation.claim(claim_key)
            try:job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            except BaseException:
                generation.release(claim_key);raise
            def worker():
                started=time.monotonic();revision=body.board_revision;completed=[]
                try:
                    for index,task in enumerate(plan['jobs']):
                        check_cancel(job)
                        _,_,current,latest=context(pid)
                        current_state=latest.snapshot(body.revision);current_board=bs.snapshot(revision)
                        review_now=board.review(current_board,current_state,current,direction=True)
                        if review_now['issues']:raise ValueError('; '.join(review_now['issues']))
                        shot=board.shot_by_id(current_board,task['shot'])
                        row=next(x for x in review_now['direction']['shots'] if x['shot']==task['shot'])
                        if shot['selected'] is not None or not row['can_generate']:
                            raise board.Conflict('Shot no longer eligible; review again')
                        by_id={r['id']:r for r in current_board['references']}
                        if shot['references']!=task['references']:raise board.Conflict('Reference order changed')
                        # Both generation and recovery must prove the current ordered
                        # reference pixels. A registry fingerprint alone is not enough.
                        images=[]
                        for ident,version in zip(task['references'],task['reference_versions']):
                            check_cancel(job);r=by_id[ident]
                            if r['version']!=version or board.asset_version(current,r['asset'],r['offset'],1)!=version:
                                raise ValueError('Campaign reference changed')
                            p=Path(current[r['asset']]['path']).resolve()
                            png=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',f"{r['offset']/30:.9f}",'-i',str(p),'-frames:v','1','-an','-vf','scale=384:216:force_original_aspect_ratio=decrease','-threads','1','-f','image2pipe','-vcodec','png','-'],timeout=15)
                            if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)>2_000_000:
                                raise ValueError('Invalid campaign reference image')
                            if board.asset_version(current,r['asset'],r['offset'],1)!=version:raise ValueError('Reference changed during decode')
                            images.append(png)
                        reference_hashes=[hashlib.sha256(png).hexdigest() for png in images]
                        if task['action']=='recover':
                            key=task['asset']
                            if key not in current or not generation.recoverable(current[key],task,reference_hashes):
                                raise ValueError('Recovered take provenance or decoded reference changed; review manually')
                            if any(t['asset']==key for t in shot['takes']):
                                raise board.Conflict('Recovered take already registered')
                            with job_lock:jobs[job].update(stage='recovering_take',progress=min(94,int((index+.8)*95/len(plan['jobs']))))
                        else:
                            def report(n):
                                with job_lock:jobs[job].update(stage='local_video_generation',progress=min(94,int((index+n/100)*95/len(plan['jobs']))))
                            with tempfile.TemporaryDirectory(prefix='.campaign-',dir=root) as tmp:
                                video=Path(tmp)/'take.mp4'
                                settings=comfy.render(task['template'],task['prompt'],task['seed'],task['frames'],images,video,
                                                      cancel=lambda:check_cancel(job),progress=report,expected_version=task['template_sha256'])
                                check_cancel(job);settings['campaign_key']=task['campaign_key'];settings['reference_versions']=task['reference_versions']
                                if settings.get('reference_sha256')!=reference_hashes:raise ValueError('Generated reference provenance mismatch')
                                key=blender.publish(root,video,settings,shot['id'],shot['references'],provider='comfy')
                        _,_,current,latest=context(pid)
                        current_state=latest.snapshot(body.revision);current_board=bs.snapshot(revision)
                        if board.review(current_board,current_state,current)['issues']:raise ValueError('Board media changed during generation')
                        check_cancel(job)
                        updated=bs.edit(revision,{'op':'take','shot':shot['id'],'asset':key,'offset':0},current_state,current,
                                        guard=lambda:(check_cancel(job),latest.snapshot(body.revision)))
                        revision=updated['revision']
                        completed.append({'shot':shot['id'],'asset':key,'action':task['action'],'quality':board.shot_by_id(updated,shot['id'])['takes'][-1]['quality']})
                        with job_lock:jobs[job]['outputs']={'completed':list(completed),'board_revision':revision,'notice':'Completed takes are registered; review before selecting.'}
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'completed':completed,'board_revision':revision,'notice':'Generated and recovered takes registered. Review and select explicitly.'})
                except Exception as exc:fail_job(job,exc,started)
                finally:generation.release(claim_key)
            try:executor.submit(worker)
            except Exception as exc:
                generation.release(claim_key);fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start campaign') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/comfy-take')
    def comfy_take(pid:str,body:ComfyTakeRequest):
        def f():
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            issues=board.review(saved,state,a)['issues']
            if issues:raise ValueError('; '.join(issues))
            shot=board.shot_by_id(saved,body.shot);n=shot['end']-shot['start']
            if not 24<=n<=180 or len(shot['takes'])>=8:raise ValueError('Choose a 0.8–6 second shot with an available take slot')
            template=next((x for x in comfy.catalog(versions=True) if x['id']==body.template),None)
            if template is None:raise ValueError('Choose an operator-installed ComfyUI workflow')
            if template['references']!=len(shot['references']):raise ValueError('Workflow must accept every assigned shot reference')
            refs={r['id']:r for r in saved['references']}
            assigned=[refs[k] for k in shot['references']]
            text='\n'.join(x for x in (body.prompt.strip(),saved['concept'],'Framing: '+shot['framing']+'; motion: '+shot['motion'],'References: '+', '.join(r['name'] for r in assigned) if assigned else '') if x)
            if not body.prompt.strip() or len(text)>1800:raise ValueError('Shorten the prompt or creative concept to fit the generation budget')
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='local_video_generation',progress=min(94,n))
                    images=[]
                    for r in assigned:
                        check_cancel(job)
                        if board.asset_version(a,r['asset'],r['offset'],1)!=r['version']:raise ValueError('Generation reference changed')
                        p=Path(a[r['asset']]['path']).resolve()
                        png=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',f"{r['offset']/30:.9f}",'-i',str(p),'-frames:v','1','-an','-vf','scale=384:216:force_original_aspect_ratio=decrease','-threads','1','-f','image2pipe','-vcodec','png','-'],timeout=15)
                        if board.asset_version(a,r['asset'],r['offset'],1)!=r['version']:raise ValueError('Generation reference changed during decode')
                        images.append(png)
                    with tempfile.TemporaryDirectory(prefix='.comfy-job-',dir=root) as tmp:
                        video=Path(tmp)/'take.mp4'
                        settings=comfy.render(body.template,text,body.seed,n,images,video,cancel=lambda:check_cancel(job),progress=report,expected_version=template['sha256'])
                        check_cancel(job);settings['reference_versions']=[r['version'] for r in assigned]
                        key=blender.publish(root,video,settings,shot['id'],shot['references'],provider='comfy')
                    attached,notice=attach_generated_take(pid,body,bs,key)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'asset_id':key,'attached':attached,'notice':notice,'seconds':n/30,'video':f'/api/projects/{pid}/sequence/comfy-media/{key}'})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start local generation') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/emblem-take')
    def emblem_take(pid:str,body:EmblemTakeRequest):
        def f():
            if emblem.configured() is None:raise ValueError('Configure the optional 3D emblem Python runtime')
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            issues=board.review(saved,state,a)['issues']
            if issues:raise ValueError('; '.join(issues))
            shot=board.shot_by_id(saved,body.shot);n=shot['end']-shot['start']
            if not 24<=n<=180 or len(shot['takes'])>=8:raise ValueError('Choose a 0.8–6 second shot with a free take slot')
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='emblem_stage',progress=min(94,n))
                    with tempfile.TemporaryDirectory(prefix='.emblem-job-',dir=root) as tmp:
                        video=Path(tmp)/'take.mp4'
                        settings=emblem.render(shot['framing'],n,body.format,body.motion,body.finish,video,cancel=lambda:check_cancel(job),progress=report)
                        check_cancel(job)
                        key=blender.publish(root,video,settings,body.shot,[],provider='emblem')
                    attached,notice=attach_generated_take(pid,body,bs,key)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'asset_id':key,'attached':attached,'notice':notice,'seconds':n/30,'video':f'/api/projects/{pid}/sequence/emblem-media/{key}'})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start emblem take') from exc
            return {'job_id':job}
        return respond(f)

    @router.get('/emblem-media/{asset_id}')
    def emblem_media(pid:str,asset_id:str):
        def f():
            root,_,_,_=context(pid);asset=blender.assets(root,provider='emblem').get(asset_id)
            if asset is None:raise HTTPException(404,'Unknown emblem take')
            return FileResponse(asset['path'],media_type='video/mp4')
        return respond(f)

    @router.post('/talkinghead-take')
    def portrait_take(pid:str,body:PortraitTakeRequest):
        def f():
            port=portrait.configured_port()
            if port is None:raise ValueError('Configure the local Talking Head provider on the server')
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            plan=portrait.plan(state,a,saved,body.shot,body.reference,body.audio_layer)
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='portrait_performance',progress=min(94,n))
                    with tempfile.TemporaryDirectory(prefix='.portrait-job-',dir=root) as tmp:
                        video,settings=portrait.render(plan,tmp,port=port,layout=body.layout,emotion=body.emotion,head_motion=body.head_motion,gestures=body.gestures,cancel=lambda:check_cancel(job),progress=report)
                        check_cancel(job);portrait.unchanged(plan)
                        key=blender.publish(root,video,settings,body.shot,[body.reference],provider='talkinghead')
                    attached,notice=attach_generated_take(pid,body,bs,key)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'asset_id':key,'attached':attached,'notice':notice+' Check identity and lip sync before selection.','seconds':plan['frames']/30,'video':f'/api/projects/{pid}/sequence/talkinghead-media/{key}'})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start portrait performance') from exc
            return {'job_id':job}
        return respond(f)

    @router.get('/talkinghead-media/{asset_id}')
    def portrait_media(pid:str,asset_id:str):
        def f():
            root,_,_,_=context(pid);asset=blender.assets(root,provider='talkinghead').get(asset_id)
            if asset is None:raise HTTPException(404,'Unknown portrait take')
            return FileResponse(asset['path'],media_type='video/mp4')
        return respond(f)

    @router.get('/comfy-media/{asset_id}')
    def comfy_media(pid:str,asset_id:str):
        def f():
            root,_,_,_=context(pid)
            asset=blender.assets(root,provider='comfy').get(asset_id)
            if asset is None:raise HTTPException(404,'Unknown generated take')
            return FileResponse(asset['path'],media_type='video/mp4')
        return respond(f)

    def attach_generated_take(pid,body,bs,key):
        try:
            _,_,current,latest=context(pid)
            current_state=latest.snapshot(body.revision)
            current_board=bs.snapshot(body.board_revision)
            issues=board.review(current_board,current_state,current)['issues']
            if issues:raise ValueError('; '.join(issues))
            updated=bs.edit(body.board_revision,{'op':'take','shot':body.shot,'asset':key,'offset':0},current_state,current,guard=lambda:latest.snapshot(body.revision))
            measured=board.shot_by_id(updated,body.shot)['takes'][-1]['quality']
            return True,'Take registered; review and select it explicitly.' if measured is not None else 'Take registered, but no qualifying picture-quality window was measured.'
        except (ValueError,OSError,RuntimeError,KeyError,subprocess.SubprocessError) as exc:
            return False,'Rendered asset saved, not attached to shot: '+str(exc)[:160]

    @router.post('/blender-take')
    def blender_take(pid:str,body:BlenderTakeRequest):
        def f():
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            review=board.review(saved,state,a)
            if review['issues']:raise ValueError('; '.join(review['issues']))
            shot=board.shot_by_id(saved,body.shot);n=shot['end']-shot['start']
            if not 24<=n<=180 or len(shot['takes'])>=8:raise ValueError('Choose a 0.8–6 second shot with an available take slot')
            if body.template not in blender.catalog():raise ValueError('Install an operator-trusted Blender template first')
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='scene_render',progress=min(94,n))
                    with tempfile.TemporaryDirectory(prefix='.blender-job-',dir=root) as tmp:
                        video=Path(tmp)/'take.mp4'
                        settings=blender.render(body.template,shot['framing'],n,body.format,body.seed,video,variant=body.variant,cancel=lambda:check_cancel(job),progress=report)
                        check_cancel(job)
                        key=blender.publish(root,video,settings,shot['id'],shot['references'])
                    attached,notice=attach_generated_take(pid,body,bs,key)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'asset_id':key,'attached':attached,'notice':notice,'seconds':n/30,'video':f'/api/projects/{pid}/sequence/blender-media/{key}'})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start Blender take') from exc
            return {'job_id':job}
        return respond(f)

    @router.get('/blender-media/{asset_id}')
    def blender_media(pid:str,asset_id:str):
        def f():
            root,_,_,_=context(pid)
            asset=blender.assets(root).get(asset_id)
            if asset is None:raise HTTPException(404,'Unknown Blender take')
            return FileResponse(asset['path'],media_type='video/mp4')
        return respond(f)

    @router.post('/vocal-review')
    def vocal_review(pid:str,body:VocalReviewRequest):
        def f():
            from studio_sequence_vocal import review,selection,script_lines
            if recognize_audio is None:raise ValueError('Local speech recognition is not configured')
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            _,_,version=selection(state,a,body.music_layer);script_lines(body.lyrics)
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='vocal_timing_review',progress=min(99,n))
                    result=review(state,a,body.music_layer,body.lyrics,recognize_audio,cancel=lambda:check_cancel(job),progress=report)
                    check_cancel(job)
                    _,_,current,latest=context(pid);latest_state=latest.snapshot(body.revision)
                    if selection(latest_state,current,body.music_layer)[2]!=version:raise ValueError('Vocal source changed; review again')
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={**result,'revision':body.revision})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start vocal review') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/take-comparison')
    def take_comparison(pid:str,body:ScoutRequest):
        def f():
            from studio_take_comparison import compare
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            issues=board.review(saved,state,a)['issues']
            if issues:raise ValueError('; '.join(issues))
            if not board.shot_by_id(saved,body.shot)['takes']:raise ValueError('Register alternate takes before comparing')
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    with job_lock:jobs[job].update(stage='take_comparison',progress=10)
                    result=compare(saved,a,body.shot,board.asset_version,cancel=lambda:check_cancel(job))
                    _,_,current,latest=context(pid);latest_state=latest.snapshot(body.revision);current_board=bs.snapshot(body.board_revision)
                    issues=board.review(current_board,latest_state,current)['issues']
                    if issues:raise ValueError('; '.join(issues))
                    check_cancel(job)
                    image=result.pop('image')
                    if len(image)>3_000_000:raise ValueError('Comparison image exceeds budget')
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={**result,'image':'data:image/jpeg;base64,'+base64.b64encode(image).decode('ascii'),'revision':body.revision,'board_revision':body.board_revision,'shot':body.shot})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start take comparison') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/base-preview')
    def base_preview(pid:str,body:BasePreviewRequest):
        def f():
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            width,height=SEQUENCE_FORMATS[body.format];scale=min(1,480/max(width,height))
            w=max(2,round(width*scale/2)*2);h=max(2,round(height*scale/2)*2)
            try:image=tracked.preview_frame(state,a,body.at,w,h)
            except subprocess.TimeoutExpired as exc:raise ValueError('Base picture preview timed out') from exc
            store.snapshot(body.revision)
            asset,frame=tracked.preview_source(state,body.at)
            return {'image':'data:image/jpeg;base64,'+base64.b64encode(image).decode('ascii'),'at':body.at,'asset':asset,'source_frame':frame,'revision':body.revision}
        return respond(f)

    @router.post('/production-plan')
    def production_plan(pid:str,body:ProductionPlanRequest):
        def f():
            from studio_cinematic_music import sequence_plan,cutaway_actions
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            result=sequence_plan(state,a,body.music_layer,body.style,body.lyrics,lrc=body.lrc)
            actions=cutaway_actions(result,state,a,quality_scan=documentary.windows,finish=body.finish)
            result['finish']=body.finish
            action={'op':'batch','actions':actions} if actions else None
            if action:seq.apply(state,action,a)
            store.snapshot(body.revision)
            return {**result,'revision':body.revision,'action':action}
        return respond(f)

    @router.post('/cue-review')
    def cue_review(pid:str,body:Request):
        def f():
            from studio_cinematic_cues import sequence_review
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            result=sequence_review(state,a,body.instruction)
            store.snapshot(body.revision)
            return {**result,'revision':body.revision}
        return respond(f)
    @router.post('/scene-preview')
    def scene_preview(pid:str,body:ScenePreviewRequest):
        def f():
            from studio_scene_preview import preview
            _,_,_,store=context(pid);store.snapshot(body.revision)
            backend=scene_kit.configured_backend()
            if backend is None:raise ValueError('Optional local scene renderer is not configured')
            result=preview(body.scene,body.frame,body.quality,backend=backend)
            store.snapshot(body.revision)
            png=result.pop('png')
            return {**result,'image':'data:image/png;base64,'+base64.b64encode(png).decode('ascii'),'revision':body.revision}
        return respond(f)
    @router.post('/scene-render')
    def scene_render(pid:str,body:SceneRenderRequest):
        return submit_scene(pid,body)
    @router.post('/scene-direct')
    def scene_direct(pid:str,body:DirectedSceneRequest):
        return submit_scene(pid,body)

    def submit_scene(pid,body):
        def f():
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            directed=isinstance(body,DirectedSceneRequest)
            if directed:
                from studio_scene_direction import selection, compile_direction
            scene=scene_kit.validate(body.scene)
            backend=scene_kit.configured_backend()
            if backend is None:raise ValueError('Optional local scene renderer is not configured')
            if scene['schema'] in (3,4) and not stage_scene.supported(backend):raise ValueError('Install a stage-capable native renderer (R18 or newer)')
            w,h=scene_kit.render_size(scene,body.format);ident=scene_kit.scene_id(scene,w,h)
            selected=selection(state,a,scene,body.music_layer,body.at) if directed else None
            if not directed and ident in a:raise ValueError('This immutable take already exists; choose it in the picture asset list')
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    with job_lock:jobs[job].update(stage='scene_render',progress=5)
                    with tempfile.TemporaryDirectory(prefix='.scene-job-',dir=root) as tmp:
                        video=Path(tmp)/'take.mp4'
                        def report(n):
                            with job_lock:jobs[job].update(stage='scene_render',progress=5+round(85*n/scene['frames']))
                        direction=None;payload=None
                        if directed:
                            with job_lock:jobs[job].update(stage='music_analysis',progress=2)
                            check_cancel(job)
                            payload,direction=compile_direction(scene,selected, cancel=lambda:check_cancel(job))
                            if cinematic_assets.directed_id(scene,w,h,direction) in a:raise ValueError('This directed take already exists; choose it in the rendered takes')
                        with job_lock:jobs[job].update(stage='scene_render',progress=5)
                        scene_kit.render(scene,video,backend=backend,width=w,height=h,cancel=lambda:check_cancel(job),progress=report,stage_payload=payload)
                        with job_lock:jobs[job].update(stage='scene_publish',progress=96)
                        check_cancel(job)
                        with seq.LOCK:
                            check_cancel(job)
                            if directed:store.snapshot(body.revision)
                            key=cinematic_assets.publish(root,scene,video,w,h,direction=direction)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'asset_id':key,'seconds':scene['frames']/scene['fps']})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start scene render') from exc
            return {'job_id':job}
        return respond(f)
    @router.get('/cinematic-media/{asset_id}')
    def cinematic_media(pid:str,asset_id:str):
        def f():
            root,_,_,_=context(pid)
            asset=cinematic_assets.assets(root).get(asset_id)
            if asset is None:raise HTTPException(404,'Unknown cinematic take')
            return FileResponse(asset['path'],media_type='video/mp4')
        return respond(f)
    @router.post('/footage')
    def upload_footage(pid:str,metadata:str=Form(...),file:UploadFile=File(...)):
        def f():
            root,_,_,_=context(pid)
            if len(metadata)>8192:raise ValueError('Footage metadata exceeds limit')
            return documentary.import_clip(root,file.file,file.filename or '',json.loads(metadata),probe_media)
        try:return respond(f)
        finally:file.file.close()
    @router.post('/music')
    def upload_music(pid:str,file:UploadFile=File(...)):
        def f():
            root,data,_,store=context(pid)
            ext=Path(file.filename or '').suffix.lower()
            if ext not in {'.wav','.mp3','.m4a','.aac','.ogg','.flac'}:raise ValueError('Choose an audio file: WAV, MP3, M4A, AAC, OGG, FLAC')
            folder=root/'sequence-music';folder.mkdir(exist_ok=True)
            if folder.is_symlink() or folder.resolve().parent!=root.resolve():raise ValueError('Invalid music directory')
            name=re.sub('[^a-z0-9]+','-',Path(file.filename or '').stem.lower()).strip('-')[:20] or 'track'
            key='music-'+name+'-'+uuid.uuid4().hex[:8]
            # Validate before publication. All files stay in the project, never sent to a model.
            with seq.LOCK:
                if len(list(folder.iterdir()))>=8:raise ValueError('At most 8 project music tracks')
                fd,tmp=tempfile.mkstemp(prefix='.music-',suffix=ext,dir=root)
                try:
                    with os.fdopen(fd,'wb') as out:
                        total=0
                        while chunk:=file.file.read(1024*1024):
                            total+=len(chunk)
                            if total>40*1024*1024:raise ValueError('Music file exceeds 40 MiB')
                            out.write(chunk)
                    info=probe_media(Path(tmp))
                    if not info.get('has_audio') or not 0<float(info['duration'])<=1800:raise ValueError('Choose readable audio up to 30 minutes')
                    os.replace(tmp,folder/(key+ext))
                finally:Path(tmp).unlink(missing_ok=True)
            return {'id':key,'duration':float(info['duration'])}
        try:return respond(f)
        finally:file.file.close()
    @router.post('/tracking-frame')
    def tracking_frame(pid:str,body:TrackingFrame):
        def f():
            _,_,assets,store=context(pid);state=store.snapshot(body.revision)
            w,h=FORMATS[body.format]
            try:picture=tracked.preview_frame(state,assets,body.at,w,h)
            except subprocess.TimeoutExpired as exc:raise ValueError('Tracking reference frame timed out') from exc
            candidates=[];checked=0;message=''
            if body.discover!='manual':
                try:picture,candidates,checked,message=tracked.discover(state,assets,body.at,w,h,body.discover,picture,body.length)
                except subprocess.TimeoutExpired as exc:raise ValueError('Tracking discovery timed out') from exc
            store.snapshot(body.revision)
            return {'image':base64.b64encode(picture).decode('ascii'),'at':body.at,'revision':body.revision,'candidates':candidates,'checked_frames':checked,'discovery_message':message}
        return respond(f)
    @router.post('/preview-edit')
    def preview(pid:str,body:Mutation):
        def f():
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            if body.action.get('op')!='ripple':raise ValueError('Preview supports ripple edits')
            candidate=seq.apply(state,body.action,a);candidate.pop('media',None)
            return {'revision':body.revision,'state':candidate}
        return respond(f)
    @router.post('/edit')
    def mutate(pid:str,body:Mutation):return respond(lambda:context(pid)[3].mutate(body.revision,body.action))
    @router.post('/creative')
    def suggest(pid:str,body:Request):
        def f():
            _,data,a,store=context(pid);s=store.snapshot(body.revision)
            if body.mode=='documentary':
                return {**documentary.propose(s,a,data.get('original_words') or [],body.instruction),'revision':body.revision}
            if body.mode=='semantic':
                from studio_sequence_semantic import propose
                return {**propose(s,a,data.get('original_words') or [],body.instruction),'revision':body.revision}
            if body.mode=='film':
                from studio_sequence_autofilm import propose
                return {**propose(s,a,data.get('original_words') or [],body.instruction),'revision':body.revision}
            if body.model:
                from studio_sequence_model import propose
                proposal=propose(s,a,data.get('original_words') or [],body.instruction,body.model)
                return {'suggestions':[{'reason':proposal['reason'],'action':proposal['action'],'preview':proposal['preview']}],'warning':proposal['warning'],'revision':body.revision}
            return {**creative.suggest(s,a,data.get('original_words') or [],body.instruction),'revision':body.revision}
        return respond(f)
    @router.post('/render')
    def render(pid:str,body:Request):
        def f():
            root,data,a,store=context(pid);s=store.snapshot(body.revision)
            if body.format=='2160p' and any(x['kind'] in ('tracked','participant','editorial') for x in s['layers']):raise ValueError('Use 1080p for tracking, participant and editorial layers until UHD validation is complete')
            words=tl.remap_words(data.get('original_words') or [],s['base']);caption_ass=None;caption_vtt=None
            w,h=SEQUENCE_FORMATS[body.format]
            if body.caption_style!='off':
                from studio_cinematic_captions import build,build_vtt
                if body.caption_words:words=body.caption_words
                caption_ass=build(words,s['base']['frames'],w,h,body.caption_style)
                caption_vtt=build_vtt(words,s['base']['frames'])
            settings=sanitize_settings(data.get('settings') or {});job=register_job(pid,'sequence',settings);destination=root/f'sequence-{job}.mp4'
            def worker():
                started=time.monotonic()
                try:
                    def progress(n):
                        with job_lock:jobs[job].update(stage='timeline_render',progress=min(99,n))
                    with export_bundle.workspace(destination,cancel=lambda:check_cancel(job)) as out:
                        encoding=renderer.render(s,a,out,width=w,height=h,cancel=lambda:check_cancel(job),progress=progress,encoder=body.encoder,**({'caption_ass':caption_ass} if caption_ass else {}))
                        if not isinstance(encoding,dict):encoding={}
                        if body.review_picture:
                            from studio_sequence_visual_review import review
                            encoding['visual_review']=review(out,s,a,w,h,cancel=lambda:check_cancel(job))
                        if body.deep_review:
                            from studio_sequence_deep_review import review as deep_review
                            with job_lock:jobs[job].update(stage='export_quality_review',progress=99)
                            encoding['deep_review']=deep_review(out,s['base']['frames'],cancel=lambda:check_cancel(job))
                        check_cancel(job);caption=out.with_suffix('.vtt');temp=caption.with_suffix('.tmp')
                        try:temp.write_text(caption_vtt if caption_vtt is not None else edit.to_vtt(edit.cues_from_words(words)),encoding='utf-8');os.replace(temp,caption)
                        finally:temp.unlink(missing_ok=True)
                        if caption_ass:
                            path=out.with_suffix('.ass');temp=path.with_suffix('.ass.tmp')
                            try:temp.write_text(caption_ass,encoding='utf-8');os.replace(temp,path)
                            finally:temp.unlink(missing_ok=True)
                            encoding['styled_captions']=f'/api/projects/{pid}/sequence/output/{job}.ass'
                        credits=documentary.credits(s,a)
                        if credits['footage']:
                            path=out.with_suffix('.json');temp=path.with_suffix('.tmp')
                            try:temp.write_text(json.dumps(credits,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,path)
                            finally:temp.unlink(missing_ok=True)
                            encoding['credits']=f'/api/projects/{pid}/sequence/output/{job}.json'
                        seq.validate(s,a)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'video':f'/api/projects/{pid}/sequence/output/{job}.mp4','captions':f'/api/projects/{pid}/sequence/output/{job}.vtt','revision':body.revision,'seconds':s['base']['frames']/30,**encoding})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start render') from exc
            return {'job_id':job}
        return respond(f)
    @router.get('/output/{filename}')
    def output(pid:str,filename:str):
        p=export_bundle.available(project_dir(pid),filename)
        if p is None:raise HTTPException(404,'Export is not ready')
        return FileResponse(p,media_type={'.mp4':'video/mp4','.vtt':'text/vtt','.ass':'text/plain','.json':'application/json'}[p.suffix],filename='SkellyMotion-Sequence'+p.suffix)
    return router
)
    seed:int=Field(default=0,ge=0,le=999999,strict=True)
    variant:int=Field(default=1,ge=1,le=3,strict=True)

class ComfyTakeRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    shot:int=Field(ge=1,le=1000,strict=True)
    template:str=Field(pattern=r'^[a-z0-9][a-z0-9_-]{0,39}$')
    prompt:str=Field(min_length=1,max_length=600)
    seed:int=Field(default=0,ge=0,le=999999999,strict=True)

class EmblemTakeRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    shot:int=Field(ge=1,le=1000,strict=True)
    format:str=Field(default='preview',pattern=r'^(preview|720p|1080p)$')
    motion:str=Field(default='orbit',pattern=r'^(orbit|locked|push)$')
    finish:str=Field(default='transform',pattern=r'^(steel|crimson|transform)$')

class PortraitTakeRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    shot:int=Field(ge=1,le=1000,strict=True)
    reference:str=Field(pattern=r'^[a-z0-9_-]{1,40}$')
    audio_layer:str=Field(min_length=1,max_length=40)
    layout:str=Field(default='landscape',pattern=r'^(landscape|portrait|square)$')
    emotion:str=Field(default='neutral',pattern=r'^(neutral|happy|sad|angry|fear|surprise|disgust|contempt)$')
    head_motion:float=Field(default=1.,ge=0,le=2,strict=True)
    gestures:bool=Field(default=False,strict=True)

class GenerationCampaignRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    direction:str=Field(min_length=1,max_length=600)
    seed:int=Field(default=0,ge=0,le=999999999,strict=True)
    limit:int=Field(default=4,ge=1,le=6,strict=True)
    recipe_id:str=Field(default='',pattern=r'^(?:[a-z0-9][a-z0-9_-]{0,39})?$')
    creative_profile:str=Field(default='standard',pattern=r'^(standard|rural_horror)$')
    plan_id:str=Field(default='',pattern=r'^(?:[a-f0-9]{64})?$')

class ProductionBoardRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    board_revision:int=Field(ge=0,strict=True)
    command:dict

class StemSyncRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    mix_layer:str=Field(min_length=1,max_length=40)
    cameras:list[str]=Field(min_length=1,max_length=6)

class StemPlanRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    mix_layer:str=Field(min_length=1,max_length=40)
    pairs:list[dict]=Field(min_length=2,max_length=6)
    min_beats:int=Field(default=4,ge=1,le=16,strict=True)
    sync_versions:dict[str,str]=Field(default_factory=dict,max_length=7)

class ProductionPlanRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    music_layer:str=Field(min_length=1,max_length=40)
    style:str=Field(default='narrative',pattern=r'^(performance|narrative|abstract)$')
    lyrics:list[dict]=Field(default_factory=list,max_length=1000)
    lrc:str=Field(default='',max_length=80000)
    finish:bool=False

class ScenePreviewRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    scene:dict
    frame:int=Field(ge=0,le=1799,strict=True)
    quality:str=Field(default='fast',pattern=r'^(fast|detail)$')

class SceneRenderRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    scene:dict
    format:str=Field(default='preview',pattern=r'^(preview|720p|1080p|2160p)$')

class DirectedSceneRequest(SceneRenderRequest):
    music_layer:str=Field(min_length=1,max_length=40,pattern=r'^[a-z0-9_-]+$')
    at:int=Field(ge=0,le=54000,strict=True)

class CinematicTrackRequest(BaseModel):
    revision:int=Field(ge=0,strict=True)
    scene:dict
    music_layer:str=Field(default='',max_length=40)
    at:int=Field(default=0,ge=0,le=54000,strict=True)
    channels:list[str]=Field(default_factory=lambda:['motion'],min_length=1,max_length=6)
    radius:int=Field(default=6,ge=0,le=12,strict=True)

def build_router(*,project_dir,read_project,broll_library,brand_asset,probe_media,register_job,executor,jobs,job_lock,fail_job,check_cancel,sanitize_settings,recognize_audio=None):
    router=APIRouter(prefix='/api/projects/{pid}/sequence')
    inspect_media=cached_probe(probe_media)
    def context(pid):
        data=read_project(pid);root=project_dir(pid)
        if data.get('kind')!='clip_source' or data.get('status')!='ready':raise HTTPException(409,'Finish recording analysis first')
        source=root/data['source_file']
        if source.resolve().parent!=root.resolve():raise ValueError('Invalid source path')
        def asset(path,keys=(),music=False):
            path=Path(path)
            if not path.is_file() or path.is_symlink():raise ValueError('Missing media')
            info=inspect_media(path)
            if not info.get('has_audio') and not info.get('has_video'):raise ValueError('Unreadable media')
            return {'path':path,'duration':float(info['duration']),'has_audio':bool(info.get('has_audio')),'has_video':bool(info.get('has_video')),'music':music,'keywords':list(keys)}
        assets={'source':asset(source)}
        for item in broll_library():
            k=item['name'];keys=item.get('keywords') or []
            if k in ('source','brand-music') or not re.fullmatch('[a-z0-9][a-z0-9_-]{0,39}',k):continue
            try:assets[k]=asset(item['path'],keys,any(v.casefold() in ('music','soundtrack','score','instrumental') for v in keys))
            except (ValueError,OSError,RuntimeError):continue
        assets.update({k:v for k,v in documentary.assets(root).items() if k not in assets})
        assets.update({k:v for k,v in scene_assets(root).items() if k not in assets})
        for key,value in cinematic_assets.assets(root).items():
            if key in assets:raise ValueError('Cinematic scene asset ID collision')
            assets[key]=value
        for provider in ('blender','comfy','talkinghead','emblem'):
            for key,value in blender.assets(root,provider=provider).items():
                if key in assets:raise ValueError('Generated take asset ID collision')
                assets[key]=value
        assets.update({k:v for k,v in participant_artworks(root).items() if k not in assets})
        folder=root/'sequence-music'
        if folder.is_dir() and not folder.is_symlink():
            for track in sorted(folder.iterdir())[:8]:
                if re.fullmatch(r'music-[a-z0-9-]{1,30}\.(wav|mp3|m4a|aac|ogg|flac)',track.name) and track.is_file() and not track.is_symlink():
                    try:assets[track.stem]=asset(track,music=True)
                    except (ValueError,OSError,RuntimeError):continue
        track=brand_asset('music')
        if track:
            try:assets['brand-music']=asset(track,music=True)
            except (ValueError,OSError,RuntimeError):pass
        return root,data,assets,seq.Store(root,assets)
    def respond(fn):
        try:return fn()
        except (seq.Conflict,board.Conflict) as exc:raise HTTPException(409,str(exc)) from exc
        except (ValueError,OSError,RuntimeError,KeyError,TypeError,IndexError) as exc:raise HTTPException(422,str(exc)[:300]) from exc
    @router.get('')
    def get(pid:str):
        def f():
            _,_,a,store=context(pid);return {**store.get(),'scene_renderer_available':bool(scene_kit.configured_backend()),'stage_renderer_available':stage_scene.supported(scene_kit.configured_backend()),'blender_templates':blender.catalog(),'comfy_templates':comfy.catalog(),'talkinghead_configured':portrait.configured_port() is not None,'emblem_configured':emblem.configured() is not None,'vocal_review_available':recognize_audio is not None,'assets':[{**{k:v for k,v in x.items() if k!='path'},'id':k} for k,x in a.items()]}
        return respond(f)
    @router.get('/comfy-preflight/{template}')
    def comfy_preflight(pid:str,template:str):
        def f():
            context(pid)
            return comfy.check_runtime(template)
        return respond(f)
    @router.post('/cinematic-tracks/compile')
    def cinematic_tracks_compile(pid:str,body:CinematicTrackRequest):
        def f():
            import studio_cinematic_tracks as curves
            _,_,_,store=context(pid);store.snapshot(body.revision)
            scene_kit.validate(body.scene)
            if body.scene['schema'] in (3,4):raise ValueError('Use the native stage/character renderer')
            scene=curves.from_legacy(body.scene) if body.scene.get('schema')==1 else curves.validate(body.scene)
            result={'scene':scene,'fields':list(curves.FIELDS),'samples':curves.samples(scene),'revision':body.revision}
            store.snapshot(body.revision)
            return result
        return respond(f)
    @router.post('/cinematic-tracks/review')
    def cinematic_tracks_review(pid:str,body:CinematicTrackRequest):
        def f():
            from studio_cinematic_track_review import review
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            scene_kit.validate(body.scene)
            if body.scene['schema'] in (3,4):raise ValueError('Use the native stage/character renderer')
            result=review(state,a,body.scene,body.music_layer,body.at,body.channels,body.radius)
            store.snapshot(body.revision)
            return {**result,'revision':body.revision}
        return respond(f)
    @router.get('/production-board')
    def production_board(pid:str):
        def f():
            root,_,a,store=context(pid);v=store.get();state=store.snapshot(v['revision'])
            saved=board.Store(root).get()
            return {'board':saved,'review':board.review(saved,state,a,direction=True),'sequence_revision':v['revision']}
        return respond(f)

    @router.post('/production-board')
    def production_board_edit(pid:str,body:ProductionBoardRequest):
        def f():
            root,_,a,store=context(pid);state=store.snapshot(body.revision);bs=board.Store(root)
            if body.command.get('op') in ('place','assemble'):
                with board.LOCK:
                    saved=bs.snapshot(body.board_revision)
                    action=board.assembly_action(saved,state,a,body.command['shots'],max_pieces=tl.MAX_PIECES) if body.command['op']=='assemble' else board.prepare(saved,state,a,body.command['shots'])
                    updated=store.mutate(body.revision,action)
                    return {'board':saved,'sequence':updated,'review':board.review(saved,updated['state'],a,direction=True)}
            if body.command.get('op')=='archive':saved=bs.archive(body.board_revision,guard=lambda:store.snapshot(body.revision))
            else:saved=bs.edit(body.board_revision,body.command,state,a,guard=lambda:store.snapshot(body.revision))
            return {'board':saved,'review':board.review(saved,state,a,direction=True),'sequence_revision':body.revision}
        return respond(f)

    @router.get('/production-board/archive/{revision}')
    def production_archive(pid:str,revision:int):
        def f():
            root,_,_,_=context(pid)
            if not 0<=revision<=2147483647:raise ValueError('Invalid archive revision')
            path=root/f'production-board-archive-{revision}.json'
            if path.is_symlink() or not path.is_file() or path.stat().st_size>board.LIMIT:raise ValueError('Archive unavailable')
            return FileResponse(path,media_type='application/json',filename=path.name)
        return respond(f)

    @router.get('/production-board/reference/{reference_id}')
    def production_reference(pid:str,reference_id:str):
        def f():
            root,_,a,_=context(pid);saved=board.Store(root).get()
            ref=next((r for r in saved['references'] if r['id']==reference_id),None)
            if ref is None:raise ValueError('Unknown reference')
            if board.asset_version(a,ref['asset'],ref['offset'],1)!=ref['version']:raise ValueError('Reference media changed')
            path=Path(a[ref['asset']]['path']).resolve()
            try:
                png=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',f"{ref['offset']/30:.9f}",'-i',str(path),'-frames:v','1','-an','-vf','scale=384:216:force_original_aspect_ratio=decrease','-threads','1','-f','image2pipe','-vcodec','png','-'],timeout=15)
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:raise ValueError('Cannot decode reference frame') from exc
            if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)>1000000:raise ValueError('Invalid reference picture')
            if board.asset_version(a,ref['asset'],ref['offset'],1)!=ref['version']:raise ValueError('Reference media changed during decode')
            return Response(png,media_type='image/png',headers={'Cache-Control':'no-store'})
        return respond(f)

    @router.post('/stem-sync')
    def stem_sync(pid:str,body:StemSyncRequest):
        def f():
            from studio_stem_autosync import suggest
            from studio_stem_direction import fingerprint
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='scratch_audio_alignment',progress=min(99,n))
                    result=suggest(state,a,body.mix_layer,body.cameras,cancel=lambda:check_cancel(job),progress=report)
                    check_cancel(job)
                    _,_,current,latest=context(pid);latest.snapshot(body.revision)
                    if fingerprint(current[result['mix_asset']])!=result['mix_version']:raise ValueError('Reference mix changed; synchronize again')
                    for row in result['results']:
                        if row['offset'] is not None and fingerprint(current[row['camera']])!=row['version']:raise ValueError('Camera changed; synchronize again')
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={**result,'revision':body.revision})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start scratch alignment') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/stem-plan')
    def stem_plan(pid:str,body:StemPlanRequest):
        def f():
            from studio_stem_direction import plan
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            result=plan(state,a,body.mix_layer,body.pairs,body.min_beats)
            if any(result['action']['versions'].get(k)!=v for k,v in body.sync_versions.items()):raise ValueError('Synchronized media changed; align again or enter manual offsets')
            seq.apply(state,result['action'],a)
            store.snapshot(body.revision)
            return {**result,'revision':body.revision}
        return respond(f)

    @router.post('/interchange')
    def interchange(pid:str,body:Request):
        def f():
            from studio_cinematic_interchange import export
            _,data,a,store=context(pid);state=store.snapshot(body.revision)
            w,h=SEQUENCE_FORMATS[body.format]
            result=export(state,a,width=w,height=h,name=str(data.get('title') or 'Skell Motion'))
            store.snapshot(body.revision)
            return {**result,'revision':body.revision}
        return respond(f)

    @router.post('/footage-scout')
    def footage_scout(pid:str,body:ScoutRequest):
        def f():
            from studio_cinematic_scout import scout
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            shot=board.shot_by_id(saved,body.shot)
            if not 24<=shot['end']-shot['start']<=180 or len(shot['takes'])>=8:raise ValueError('Choose a 0.8–6 second shot with an available take slot')
            issues=board.review(saved,state,a)['issues']
            if issues:raise ValueError('; '.join(issues))
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='footage_scout',progress=min(99,n))
                    result=scout(root,saved,state,a,body.shot,body.query,cancel=lambda:check_cancel(job),progress=report)
                    check_cancel(job)
                    _,_,current,latest=context(pid)
                    current_state=latest.snapshot(body.revision);current_board=bs.snapshot(body.board_revision)
                    issues=board.review(current_board,current_state,current)['issues']
                    if issues:raise ValueError('; '.join(issues))
                    for c in result['candidates']:
                        if board.asset_version(current,c['asset'],c['offset'],c['length'])!=c['version']:raise ValueError('Scout media changed; run another review')
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={**result,'revision':body.revision,'board_revision':body.board_revision})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start footage scout') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/footage-scout/frame')
    def footage_scout_frame(pid:str,body:ScoutFrameRequest):
        def f():
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(project_dir(pid));saved=bs.snapshot(body.board_revision)
            shot=board.shot_by_id(saved,body.shot);n=shot['end']-shot['start']
            if not 24<=n<=180 or board.asset_version(a,body.asset,body.offset,n)!=body.version:raise ValueError('Scout media changed; run another review')
            path=Path(a[body.asset]['path']).resolve()
            try:
                png=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',f"{(body.offset+n//2)/30:.9f}",'-i',str(path),'-frames:v','1','-an','-vf','scale=384:216:force_original_aspect_ratio=decrease','-threads','1','-f','image2pipe','-vcodec','png','-'],timeout=15)
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:raise ValueError('Cannot decode scout frame') from exc
            if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)>1000000:raise ValueError('Invalid scout picture')
            store.snapshot(body.revision);bs.snapshot(body.board_revision)
            if board.asset_version(a,body.asset,body.offset,n)!=body.version:raise ValueError('Scout media changed during preview')
            return {'image':'data:image/png;base64,'+base64.b64encode(png).decode('ascii')}
        return respond(f)

    @router.post('/generation-campaign')
    def generation_campaign(pid:str,body:GenerationCampaignRequest):
        def f():
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            review=board.review(saved,state,a,direction=True)
            plan=generation.plan(saved,body.revision,a,review,comfy.catalog(versions=True),
                                 direction=body.direction,seed=body.seed,limit=body.limit,recipe_id=body.recipe_id,creative_profile=body.creative_profile)
            if not body.plan_id:return plan
            if body.plan_id!=plan['plan_id']:raise board.Conflict('Campaign changed; review again')
            if not plan['jobs']:raise ValueError('No eligible generation jobs')
            claim_key=str(root.resolve());generation.claim(claim_key)
            try:job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            except BaseException:
                generation.release(claim_key);raise
            def worker():
                started=time.monotonic();revision=body.board_revision;completed=[]
                try:
                    for index,task in enumerate(plan['jobs']):
                        check_cancel(job)
                        _,_,current,latest=context(pid)
                        current_state=latest.snapshot(body.revision);current_board=bs.snapshot(revision)
                        review_now=board.review(current_board,current_state,current,direction=True)
                        if review_now['issues']:raise ValueError('; '.join(review_now['issues']))
                        shot=board.shot_by_id(current_board,task['shot'])
                        row=next(x for x in review_now['direction']['shots'] if x['shot']==task['shot'])
                        if shot['selected'] is not None or not row['can_generate']:
                            raise board.Conflict('Shot no longer eligible; review again')
                        by_id={r['id']:r for r in current_board['references']}
                        if shot['references']!=task['references']:raise board.Conflict('Reference order changed')
                        # Both generation and recovery must prove the current ordered
                        # reference pixels. A registry fingerprint alone is not enough.
                        images=[]
                        for ident,version in zip(task['references'],task['reference_versions']):
                            check_cancel(job);r=by_id[ident]
                            if r['version']!=version or board.asset_version(current,r['asset'],r['offset'],1)!=version:
                                raise ValueError('Campaign reference changed')
                            p=Path(current[r['asset']]['path']).resolve()
                            png=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',f"{r['offset']/30:.9f}",'-i',str(p),'-frames:v','1','-an','-vf','scale=384:216:force_original_aspect_ratio=decrease','-threads','1','-f','image2pipe','-vcodec','png','-'],timeout=15)
                            if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)>2_000_000:
                                raise ValueError('Invalid campaign reference image')
                            if board.asset_version(current,r['asset'],r['offset'],1)!=version:raise ValueError('Reference changed during decode')
                            images.append(png)
                        reference_hashes=[hashlib.sha256(png).hexdigest() for png in images]
                        if task['action']=='recover':
                            key=task['asset']
                            if key not in current or not generation.recoverable(current[key],task,reference_hashes):
                                raise ValueError('Recovered take provenance or decoded reference changed; review manually')
                            if any(t['asset']==key for t in shot['takes']):
                                raise board.Conflict('Recovered take already registered')
                            with job_lock:jobs[job].update(stage='recovering_take',progress=min(94,int((index+.8)*95/len(plan['jobs']))))
                        else:
                            def report(n):
                                with job_lock:jobs[job].update(stage='local_video_generation',progress=min(94,int((index+n/100)*95/len(plan['jobs']))))
                            with tempfile.TemporaryDirectory(prefix='.campaign-',dir=root) as tmp:
                                video=Path(tmp)/'take.mp4'
                                settings=comfy.render(task['template'],task['prompt'],task['seed'],task['frames'],images,video,
                                                      cancel=lambda:check_cancel(job),progress=report,expected_version=task['template_sha256'])
                                check_cancel(job);settings['campaign_key']=task['campaign_key'];settings['reference_versions']=task['reference_versions']
                                if settings.get('reference_sha256')!=reference_hashes:raise ValueError('Generated reference provenance mismatch')
                                key=blender.publish(root,video,settings,shot['id'],shot['references'],provider='comfy')
                        _,_,current,latest=context(pid)
                        current_state=latest.snapshot(body.revision);current_board=bs.snapshot(revision)
                        if board.review(current_board,current_state,current)['issues']:raise ValueError('Board media changed during generation')
                        check_cancel(job)
                        updated=bs.edit(revision,{'op':'take','shot':shot['id'],'asset':key,'offset':0},current_state,current,
                                        guard=lambda:(check_cancel(job),latest.snapshot(body.revision)))
                        revision=updated['revision']
                        completed.append({'shot':shot['id'],'asset':key,'action':task['action'],'quality':board.shot_by_id(updated,shot['id'])['takes'][-1]['quality']})
                        with job_lock:jobs[job]['outputs']={'completed':list(completed),'board_revision':revision,'notice':'Completed takes are registered; review before selecting.'}
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'completed':completed,'board_revision':revision,'notice':'Generated and recovered takes registered. Review and select explicitly.'})
                except Exception as exc:fail_job(job,exc,started)
                finally:generation.release(claim_key)
            try:executor.submit(worker)
            except Exception as exc:
                generation.release(claim_key);fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start campaign') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/comfy-take')
    def comfy_take(pid:str,body:ComfyTakeRequest):
        def f():
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            issues=board.review(saved,state,a)['issues']
            if issues:raise ValueError('; '.join(issues))
            shot=board.shot_by_id(saved,body.shot);n=shot['end']-shot['start']
            if not 24<=n<=180 or len(shot['takes'])>=8:raise ValueError('Choose a 0.8–6 second shot with an available take slot')
            template=next((x for x in comfy.catalog(versions=True) if x['id']==body.template),None)
            if template is None:raise ValueError('Choose an operator-installed ComfyUI workflow')
            if template['references']!=len(shot['references']):raise ValueError('Workflow must accept every assigned shot reference')
            refs={r['id']:r for r in saved['references']}
            assigned=[refs[k] for k in shot['references']]
            text='\n'.join(x for x in (body.prompt.strip(),saved['concept'],'Framing: '+shot['framing']+'; motion: '+shot['motion'],'References: '+', '.join(r['name'] for r in assigned) if assigned else '') if x)
            if not body.prompt.strip() or len(text)>1800:raise ValueError('Shorten the prompt or creative concept to fit the generation budget')
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='local_video_generation',progress=min(94,n))
                    images=[]
                    for r in assigned:
                        check_cancel(job)
                        if board.asset_version(a,r['asset'],r['offset'],1)!=r['version']:raise ValueError('Generation reference changed')
                        p=Path(a[r['asset']]['path']).resolve()
                        png=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-ss',f"{r['offset']/30:.9f}",'-i',str(p),'-frames:v','1','-an','-vf','scale=384:216:force_original_aspect_ratio=decrease','-threads','1','-f','image2pipe','-vcodec','png','-'],timeout=15)
                        if board.asset_version(a,r['asset'],r['offset'],1)!=r['version']:raise ValueError('Generation reference changed during decode')
                        images.append(png)
                    with tempfile.TemporaryDirectory(prefix='.comfy-job-',dir=root) as tmp:
                        video=Path(tmp)/'take.mp4'
                        settings=comfy.render(body.template,text,body.seed,n,images,video,cancel=lambda:check_cancel(job),progress=report,expected_version=template['sha256'])
                        check_cancel(job);settings['reference_versions']=[r['version'] for r in assigned]
                        key=blender.publish(root,video,settings,shot['id'],shot['references'],provider='comfy')
                    attached,notice=attach_generated_take(pid,body,bs,key)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'asset_id':key,'attached':attached,'notice':notice,'seconds':n/30,'video':f'/api/projects/{pid}/sequence/comfy-media/{key}'})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start local generation') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/emblem-take')
    def emblem_take(pid:str,body:EmblemTakeRequest):
        def f():
            if emblem.configured() is None:raise ValueError('Configure the optional 3D emblem Python runtime')
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            issues=board.review(saved,state,a)['issues']
            if issues:raise ValueError('; '.join(issues))
            shot=board.shot_by_id(saved,body.shot);n=shot['end']-shot['start']
            if not 24<=n<=180 or len(shot['takes'])>=8:raise ValueError('Choose a 0.8–6 second shot with a free take slot')
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='emblem_stage',progress=min(94,n))
                    with tempfile.TemporaryDirectory(prefix='.emblem-job-',dir=root) as tmp:
                        video=Path(tmp)/'take.mp4'
                        settings=emblem.render(shot['framing'],n,body.format,body.motion,body.finish,video,cancel=lambda:check_cancel(job),progress=report)
                        check_cancel(job)
                        key=blender.publish(root,video,settings,body.shot,[],provider='emblem')
                    attached,notice=attach_generated_take(pid,body,bs,key)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'asset_id':key,'attached':attached,'notice':notice,'seconds':n/30,'video':f'/api/projects/{pid}/sequence/emblem-media/{key}'})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start emblem take') from exc
            return {'job_id':job}
        return respond(f)

    @router.get('/emblem-media/{asset_id}')
    def emblem_media(pid:str,asset_id:str):
        def f():
            root,_,_,_=context(pid);asset=blender.assets(root,provider='emblem').get(asset_id)
            if asset is None:raise HTTPException(404,'Unknown emblem take')
            return FileResponse(asset['path'],media_type='video/mp4')
        return respond(f)

    @router.post('/talkinghead-take')
    def portrait_take(pid:str,body:PortraitTakeRequest):
        def f():
            port=portrait.configured_port()
            if port is None:raise ValueError('Configure the local Talking Head provider on the server')
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            plan=portrait.plan(state,a,saved,body.shot,body.reference,body.audio_layer)
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='portrait_performance',progress=min(94,n))
                    with tempfile.TemporaryDirectory(prefix='.portrait-job-',dir=root) as tmp:
                        video,settings=portrait.render(plan,tmp,port=port,layout=body.layout,emotion=body.emotion,head_motion=body.head_motion,gestures=body.gestures,cancel=lambda:check_cancel(job),progress=report)
                        check_cancel(job);portrait.unchanged(plan)
                        key=blender.publish(root,video,settings,body.shot,[body.reference],provider='talkinghead')
                    attached,notice=attach_generated_take(pid,body,bs,key)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'asset_id':key,'attached':attached,'notice':notice+' Check identity and lip sync before selection.','seconds':plan['frames']/30,'video':f'/api/projects/{pid}/sequence/talkinghead-media/{key}'})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start portrait performance') from exc
            return {'job_id':job}
        return respond(f)

    @router.get('/talkinghead-media/{asset_id}')
    def portrait_media(pid:str,asset_id:str):
        def f():
            root,_,_,_=context(pid);asset=blender.assets(root,provider='talkinghead').get(asset_id)
            if asset is None:raise HTTPException(404,'Unknown portrait take')
            return FileResponse(asset['path'],media_type='video/mp4')
        return respond(f)

    @router.get('/comfy-media/{asset_id}')
    def comfy_media(pid:str,asset_id:str):
        def f():
            root,_,_,_=context(pid)
            asset=blender.assets(root,provider='comfy').get(asset_id)
            if asset is None:raise HTTPException(404,'Unknown generated take')
            return FileResponse(asset['path'],media_type='video/mp4')
        return respond(f)

    def attach_generated_take(pid,body,bs,key):
        try:
            _,_,current,latest=context(pid)
            current_state=latest.snapshot(body.revision)
            current_board=bs.snapshot(body.board_revision)
            issues=board.review(current_board,current_state,current)['issues']
            if issues:raise ValueError('; '.join(issues))
            updated=bs.edit(body.board_revision,{'op':'take','shot':body.shot,'asset':key,'offset':0},current_state,current,guard=lambda:latest.snapshot(body.revision))
            measured=board.shot_by_id(updated,body.shot)['takes'][-1]['quality']
            return True,'Take registered; review and select it explicitly.' if measured is not None else 'Take registered, but no qualifying picture-quality window was measured.'
        except (ValueError,OSError,RuntimeError,KeyError,subprocess.SubprocessError) as exc:
            return False,'Rendered asset saved, not attached to shot: '+str(exc)[:160]

    @router.post('/blender-take')
    def blender_take(pid:str,body:BlenderTakeRequest):
        def f():
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            review=board.review(saved,state,a)
            if review['issues']:raise ValueError('; '.join(review['issues']))
            shot=board.shot_by_id(saved,body.shot);n=shot['end']-shot['start']
            if not 24<=n<=180 or len(shot['takes'])>=8:raise ValueError('Choose a 0.8–6 second shot with an available take slot')
            if body.template not in blender.catalog():raise ValueError('Install an operator-trusted Blender template first')
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='scene_render',progress=min(94,n))
                    with tempfile.TemporaryDirectory(prefix='.blender-job-',dir=root) as tmp:
                        video=Path(tmp)/'take.mp4'
                        settings=blender.render(body.template,shot['framing'],n,body.format,body.seed,video,variant=body.variant,cancel=lambda:check_cancel(job),progress=report)
                        check_cancel(job)
                        key=blender.publish(root,video,settings,shot['id'],shot['references'])
                    attached,notice=attach_generated_take(pid,body,bs,key)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'asset_id':key,'attached':attached,'notice':notice,'seconds':n/30,'video':f'/api/projects/{pid}/sequence/blender-media/{key}'})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start Blender take') from exc
            return {'job_id':job}
        return respond(f)

    @router.get('/blender-media/{asset_id}')
    def blender_media(pid:str,asset_id:str):
        def f():
            root,_,_,_=context(pid)
            asset=blender.assets(root).get(asset_id)
            if asset is None:raise HTTPException(404,'Unknown Blender take')
            return FileResponse(asset['path'],media_type='video/mp4')
        return respond(f)

    @router.post('/vocal-review')
    def vocal_review(pid:str,body:VocalReviewRequest):
        def f():
            from studio_sequence_vocal import review,selection,script_lines
            if recognize_audio is None:raise ValueError('Local speech recognition is not configured')
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            _,_,version=selection(state,a,body.music_layer);script_lines(body.lyrics)
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    def report(n):
                        with job_lock:jobs[job].update(stage='vocal_timing_review',progress=min(99,n))
                    result=review(state,a,body.music_layer,body.lyrics,recognize_audio,cancel=lambda:check_cancel(job),progress=report)
                    check_cancel(job)
                    _,_,current,latest=context(pid);latest_state=latest.snapshot(body.revision)
                    if selection(latest_state,current,body.music_layer)[2]!=version:raise ValueError('Vocal source changed; review again')
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={**result,'revision':body.revision})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start vocal review') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/take-comparison')
    def take_comparison(pid:str,body:ScoutRequest):
        def f():
            from studio_take_comparison import compare
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            bs=board.Store(root);saved=bs.snapshot(body.board_revision)
            issues=board.review(saved,state,a)['issues']
            if issues:raise ValueError('; '.join(issues))
            if not board.shot_by_id(saved,body.shot)['takes']:raise ValueError('Register alternate takes before comparing')
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    with job_lock:jobs[job].update(stage='take_comparison',progress=10)
                    result=compare(saved,a,body.shot,board.asset_version,cancel=lambda:check_cancel(job))
                    _,_,current,latest=context(pid);latest_state=latest.snapshot(body.revision);current_board=bs.snapshot(body.board_revision)
                    issues=board.review(current_board,latest_state,current)['issues']
                    if issues:raise ValueError('; '.join(issues))
                    check_cancel(job)
                    image=result.pop('image')
                    if len(image)>3_000_000:raise ValueError('Comparison image exceeds budget')
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={**result,'image':'data:image/jpeg;base64,'+base64.b64encode(image).decode('ascii'),'revision':body.revision,'board_revision':body.board_revision,'shot':body.shot})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start take comparison') from exc
            return {'job_id':job}
        return respond(f)

    @router.post('/base-preview')
    def base_preview(pid:str,body:BasePreviewRequest):
        def f():
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            width,height=SEQUENCE_FORMATS[body.format];scale=min(1,480/max(width,height))
            w=max(2,round(width*scale/2)*2);h=max(2,round(height*scale/2)*2)
            try:image=tracked.preview_frame(state,a,body.at,w,h)
            except subprocess.TimeoutExpired as exc:raise ValueError('Base picture preview timed out') from exc
            store.snapshot(body.revision)
            asset,frame=tracked.preview_source(state,body.at)
            return {'image':'data:image/jpeg;base64,'+base64.b64encode(image).decode('ascii'),'at':body.at,'asset':asset,'source_frame':frame,'revision':body.revision}
        return respond(f)

    @router.post('/production-plan')
    def production_plan(pid:str,body:ProductionPlanRequest):
        def f():
            from studio_cinematic_music import sequence_plan,cutaway_actions
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            result=sequence_plan(state,a,body.music_layer,body.style,body.lyrics,lrc=body.lrc)
            actions=cutaway_actions(result,state,a,quality_scan=documentary.windows,finish=body.finish)
            result['finish']=body.finish
            action={'op':'batch','actions':actions} if actions else None
            if action:seq.apply(state,action,a)
            store.snapshot(body.revision)
            return {**result,'revision':body.revision,'action':action}
        return respond(f)

    @router.post('/cue-review')
    def cue_review(pid:str,body:Request):
        def f():
            from studio_cinematic_cues import sequence_review
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            result=sequence_review(state,a,body.instruction)
            store.snapshot(body.revision)
            return {**result,'revision':body.revision}
        return respond(f)
    @router.post('/scene-preview')
    def scene_preview(pid:str,body:ScenePreviewRequest):
        def f():
            from studio_scene_preview import preview
            _,_,_,store=context(pid);store.snapshot(body.revision)
            backend=scene_kit.configured_backend()
            if backend is None:raise ValueError('Optional local scene renderer is not configured')
            result=preview(body.scene,body.frame,body.quality,backend=backend)
            store.snapshot(body.revision)
            png=result.pop('png')
            return {**result,'image':'data:image/png;base64,'+base64.b64encode(png).decode('ascii'),'revision':body.revision}
        return respond(f)
    @router.post('/scene-render')
    def scene_render(pid:str,body:SceneRenderRequest):
        return submit_scene(pid,body)
    @router.post('/scene-direct')
    def scene_direct(pid:str,body:DirectedSceneRequest):
        return submit_scene(pid,body)

    def submit_scene(pid,body):
        def f():
            root,data,a,store=context(pid);state=store.snapshot(body.revision)
            directed=isinstance(body,DirectedSceneRequest)
            if directed:
                from studio_scene_direction import selection, compile_direction
            scene=scene_kit.validate(body.scene)
            backend=scene_kit.configured_backend()
            if backend is None:raise ValueError('Optional local scene renderer is not configured')
            if scene['schema'] in (3,4) and not stage_scene.supported(backend):raise ValueError('Install a stage-capable native renderer (R18 or newer)')
            w,h=scene_kit.render_size(scene,body.format);ident=scene_kit.scene_id(scene,w,h)
            selected=selection(state,a,scene,body.music_layer,body.at) if directed else None
            if not directed and ident in a:raise ValueError('This immutable take already exists; choose it in the picture asset list')
            job=register_job(pid,'cinematic_scene',sanitize_settings(data.get('settings') or {}))
            def worker():
                started=time.monotonic()
                try:
                    with job_lock:jobs[job].update(stage='scene_render',progress=5)
                    with tempfile.TemporaryDirectory(prefix='.scene-job-',dir=root) as tmp:
                        video=Path(tmp)/'take.mp4'
                        def report(n):
                            with job_lock:jobs[job].update(stage='scene_render',progress=5+round(85*n/scene['frames']))
                        direction=None;payload=None
                        if directed:
                            with job_lock:jobs[job].update(stage='music_analysis',progress=2)
                            check_cancel(job)
                            payload,direction=compile_direction(scene,selected, cancel=lambda:check_cancel(job))
                            if cinematic_assets.directed_id(scene,w,h,direction) in a:raise ValueError('This directed take already exists; choose it in the rendered takes')
                        with job_lock:jobs[job].update(stage='scene_render',progress=5)
                        scene_kit.render(scene,video,backend=backend,width=w,height=h,cancel=lambda:check_cancel(job),progress=report,stage_payload=payload)
                        with job_lock:jobs[job].update(stage='scene_publish',progress=96)
                        check_cancel(job)
                        with seq.LOCK:
                            check_cancel(job)
                            if directed:store.snapshot(body.revision)
                            key=cinematic_assets.publish(root,scene,video,w,h,direction=direction)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'asset_id':key,'seconds':scene['frames']/scene['fps']})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start scene render') from exc
            return {'job_id':job}
        return respond(f)
    @router.get('/cinematic-media/{asset_id}')
    def cinematic_media(pid:str,asset_id:str):
        def f():
            root,_,_,_=context(pid)
            asset=cinematic_assets.assets(root).get(asset_id)
            if asset is None:raise HTTPException(404,'Unknown cinematic take')
            return FileResponse(asset['path'],media_type='video/mp4')
        return respond(f)
    @router.post('/footage')
    def upload_footage(pid:str,metadata:str=Form(...),file:UploadFile=File(...)):
        def f():
            root,_,_,_=context(pid)
            if len(metadata)>8192:raise ValueError('Footage metadata exceeds limit')
            return documentary.import_clip(root,file.file,file.filename or '',json.loads(metadata),probe_media)
        try:return respond(f)
        finally:file.file.close()
    @router.post('/music')
    def upload_music(pid:str,file:UploadFile=File(...)):
        def f():
            root,data,_,store=context(pid)
            ext=Path(file.filename or '').suffix.lower()
            if ext not in {'.wav','.mp3','.m4a','.aac','.ogg','.flac'}:raise ValueError('Choose an audio file: WAV, MP3, M4A, AAC, OGG, FLAC')
            folder=root/'sequence-music';folder.mkdir(exist_ok=True)
            if folder.is_symlink() or folder.resolve().parent!=root.resolve():raise ValueError('Invalid music directory')
            name=re.sub('[^a-z0-9]+','-',Path(file.filename or '').stem.lower()).strip('-')[:20] or 'track'
            key='music-'+name+'-'+uuid.uuid4().hex[:8]
            # Validate before publication. All files stay in the project, never sent to a model.
            with seq.LOCK:
                if len(list(folder.iterdir()))>=8:raise ValueError('At most 8 project music tracks')
                fd,tmp=tempfile.mkstemp(prefix='.music-',suffix=ext,dir=root)
                try:
                    with os.fdopen(fd,'wb') as out:
                        total=0
                        while chunk:=file.file.read(1024*1024):
                            total+=len(chunk)
                            if total>40*1024*1024:raise ValueError('Music file exceeds 40 MiB')
                            out.write(chunk)
                    info=probe_media(Path(tmp))
                    if not info.get('has_audio') or not 0<float(info['duration'])<=1800:raise ValueError('Choose readable audio up to 30 minutes')
                    os.replace(tmp,folder/(key+ext))
                finally:Path(tmp).unlink(missing_ok=True)
            return {'id':key,'duration':float(info['duration'])}
        try:return respond(f)
        finally:file.file.close()
    @router.post('/tracking-frame')
    def tracking_frame(pid:str,body:TrackingFrame):
        def f():
            _,_,assets,store=context(pid);state=store.snapshot(body.revision)
            w,h=FORMATS[body.format]
            try:picture=tracked.preview_frame(state,assets,body.at,w,h)
            except subprocess.TimeoutExpired as exc:raise ValueError('Tracking reference frame timed out') from exc
            candidates=[];checked=0;message=''
            if body.discover!='manual':
                try:picture,candidates,checked,message=tracked.discover(state,assets,body.at,w,h,body.discover,picture,body.length)
                except subprocess.TimeoutExpired as exc:raise ValueError('Tracking discovery timed out') from exc
            store.snapshot(body.revision)
            return {'image':base64.b64encode(picture).decode('ascii'),'at':body.at,'revision':body.revision,'candidates':candidates,'checked_frames':checked,'discovery_message':message}
        return respond(f)
    @router.post('/preview-edit')
    def preview(pid:str,body:Mutation):
        def f():
            _,_,a,store=context(pid);state=store.snapshot(body.revision)
            if body.action.get('op')!='ripple':raise ValueError('Preview supports ripple edits')
            candidate=seq.apply(state,body.action,a);candidate.pop('media',None)
            return {'revision':body.revision,'state':candidate}
        return respond(f)
    @router.post('/edit')
    def mutate(pid:str,body:Mutation):return respond(lambda:context(pid)[3].mutate(body.revision,body.action))
    @router.post('/creative')
    def suggest(pid:str,body:Request):
        def f():
            _,data,a,store=context(pid);s=store.snapshot(body.revision)
            if body.mode=='documentary':
                return {**documentary.propose(s,a,data.get('original_words') or [],body.instruction),'revision':body.revision}
            if body.mode=='semantic':
                from studio_sequence_semantic import propose
                return {**propose(s,a,data.get('original_words') or [],body.instruction),'revision':body.revision}
            if body.mode=='film':
                from studio_sequence_autofilm import propose
                return {**propose(s,a,data.get('original_words') or [],body.instruction),'revision':body.revision}
            if body.model:
                from studio_sequence_model import propose
                proposal=propose(s,a,data.get('original_words') or [],body.instruction,body.model)
                return {'suggestions':[{'reason':proposal['reason'],'action':proposal['action'],'preview':proposal['preview']}],'warning':proposal['warning'],'revision':body.revision}
            return {**creative.suggest(s,a,data.get('original_words') or [],body.instruction),'revision':body.revision}
        return respond(f)
    @router.post('/render')
    def render(pid:str,body:Request):
        def f():
            root,data,a,store=context(pid);s=store.snapshot(body.revision)
            if body.format=='2160p' and any(x['kind'] in ('tracked','participant','editorial') for x in s['layers']):raise ValueError('Use 1080p for tracking, participant and editorial layers until UHD validation is complete')
            words=tl.remap_words(data.get('original_words') or [],s['base']);caption_ass=None;caption_vtt=None
            w,h=SEQUENCE_FORMATS[body.format]
            if body.caption_style!='off':
                from studio_cinematic_captions import build,build_vtt
                if body.caption_words:words=body.caption_words
                caption_ass=build(words,s['base']['frames'],w,h,body.caption_style)
                caption_vtt=build_vtt(words,s['base']['frames'])
            settings=sanitize_settings(data.get('settings') or {});job=register_job(pid,'sequence',settings);destination=root/f'sequence-{job}.mp4'
            def worker():
                started=time.monotonic()
                try:
                    def progress(n):
                        with job_lock:jobs[job].update(stage='timeline_render',progress=min(99,n))
                    with export_bundle.workspace(destination,cancel=lambda:check_cancel(job)) as out:
                        encoding=renderer.render(s,a,out,width=w,height=h,cancel=lambda:check_cancel(job),progress=progress,encoder=body.encoder,**({'caption_ass':caption_ass} if caption_ass else {}))
                        if not isinstance(encoding,dict):encoding={}
                        if body.review_picture:
                            from studio_sequence_visual_review import review
                            encoding['visual_review']=review(out,s,a,w,h,cancel=lambda:check_cancel(job))
                        if body.deep_review:
                            from studio_sequence_deep_review import review as deep_review
                            with job_lock:jobs[job].update(stage='export_quality_review',progress=99)
                            encoding['deep_review']=deep_review(out,s['base']['frames'],cancel=lambda:check_cancel(job))
                        check_cancel(job);caption=out.with_suffix('.vtt');temp=caption.with_suffix('.tmp')
                        try:temp.write_text(caption_vtt if caption_vtt is not None else edit.to_vtt(edit.cues_from_words(words)),encoding='utf-8');os.replace(temp,caption)
                        finally:temp.unlink(missing_ok=True)
                        if caption_ass:
                            path=out.with_suffix('.ass');temp=path.with_suffix('.ass.tmp')
                            try:temp.write_text(caption_ass,encoding='utf-8');os.replace(temp,path)
                            finally:temp.unlink(missing_ok=True)
                            encoding['styled_captions']=f'/api/projects/{pid}/sequence/output/{job}.ass'
                        credits=documentary.credits(s,a)
                        if credits['footage']:
                            path=out.with_suffix('.json');temp=path.with_suffix('.tmp')
                            try:temp.write_text(json.dumps(credits,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,path)
                            finally:temp.unlink(missing_ok=True)
                            encoding['credits']=f'/api/projects/{pid}/sequence/output/{job}.json'
                        seq.validate(s,a)
                    with job_lock:jobs[job].update(status='done',stage='complete',progress=100,outputs={'video':f'/api/projects/{pid}/sequence/output/{job}.mp4','captions':f'/api/projects/{pid}/sequence/output/{job}.vtt','revision':body.revision,'seconds':s['base']['frames']/30,**encoding})
                except Exception as exc:fail_job(job,exc,started)
            try:executor.submit(worker)
            except Exception as exc:fail_job(job,exc,time.monotonic());raise HTTPException(503,'Could not start render') from exc
            return {'job_id':job}
        return respond(f)
    @router.get('/output/{filename}')
    def output(pid:str,filename:str):
        p=export_bundle.available(project_dir(pid),filename)
        if p is None:raise HTTPException(404,'Export is not ready')
        return FileResponse(p,media_type={'.mp4':'video/mp4','.vtt':'text/vtt','.ass':'text/plain','.json':'application/json'}[p.suffix],filename='SkellyMotion-Sequence'+p.suffix)
    return router
