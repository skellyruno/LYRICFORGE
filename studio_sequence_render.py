"""Render independent picture and sound tracks against the fixed sequence clock."""
from pathlib import Path
import os, subprocess, tempfile, time, wave, array, sys
import studio_timeline as tl
import studio_sequence as seq
import studio_edit as edit
import studio_performance as perf
import studio_sequence_quality as quality
import studio_tracked_graphic as tracked
import studio_mv_live_participant as live
import studio_mv_live_editorial as editorial
import studio_cinematic_layers as cine
import studio_cinematic_effects as effects
import studio_analog_ritual as analog
from studio_atomic_publish import publish_staged
from studio_export_headroom import deliver as deliver_headroom

def run(args, cancel, timeout=1800, *, cwd=None):
    with tempfile.TemporaryFile() as err:
        p=subprocess.Popen(['ffmpeg','-hide_banner','-nostdin','-v','error','-y',*args],stdout=subprocess.DEVNULL,stderr=err,stdin=subprocess.DEVNULL,cwd=cwd,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0) if os.name=='nt' else 0)
        try:
            end=time.monotonic()+timeout
            while p.poll() is None:
                cancel()
                if time.monotonic()>end:raise TimeoutError('Sequence render timed out')
                time.sleep(.05)
            if p.returncode:
                err.seek(0,2);err.seek(max(0,err.tell()-1000));raise RuntimeError(err.read().decode('utf-8','replace'))
        finally:
            if p.poll() is None:p.kill();p.wait()

def render(state,assets,target,*,width=1280,height=720,cancel=lambda:None,progress=lambda n:None,encoder="cpu",caption_ass=None):
    seq.validate(state,assets);total=state['base']['frames'];seconds=total/30; samples=total*1600
    target=Path(target).absolute()
    if target.exists() or target.is_symlink():raise FileExistsError('Refusing to overwrite sequence output')
    def media(key):return str(Path(assets[key]['path']).resolve())
    with tempfile.TemporaryDirectory(prefix='sequence-',dir=target.parent) as tmp:
        tmp=Path(tmp);base=tmp/'base.mov'
        prepared=None if caption_ass or 'analog_ritual' in state else quality.picture_copy_source(state,assets,width,height)
        copy_picture=prepared is not None
        reusable=prepared or quality.normalized_base_source(state,assets,width,height)
        if reusable is not None:base=reusable;progress(65)
        else:tl.render(state['base'],assets,base,width=width,height=height,check_cancel=cancel,progress=lambda n,t:progress(round(65*n/t)),internal_pcm=True)
        args=['-i',str(base)]; filters=['[0:v]setpts=PTS-STARTPTS[v0]','[0:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=N/SR/TB,apad,atrim=end_sample='+str(samples)+'[voice]'];video='v0';idx=1;audio=[];music=[];tracking=[];participants=[];editorial_layers=[]
        # Live participants are composited before explicitly allowed foreground labels.
        # Other picture effects cannot overlap a live layer; retain their relative order.
        ordered=sorted(state['layers'],key=lambda x:x['kind']!='participant')
        for i,x in enumerate(ordered):
            n=x['length'];at=x['at'];dur=n/30;label=f'l{i}'
            if x['kind'] in ('visual','title'):
                if x['kind']=='title':
                    plate=tmp/f'title-{i}.png';cine.title_plate(x['title'],width,height,plate)
                    args+=['-loop','1','-framerate','30','-t',f'{dur:.9f}','-i',str(plate)]
                    f=f'[{idx}:v]fps=30,format=rgba,trim=end_frame={n},setpts=PTS-STARTPTS'
                    fi=x.get('fade_in',0);fo=x.get('fade_out',0)
                else:
                    args+=['-ss',f"{x['offset']/30:.9f}",'-i',media(x['asset'])]
                    geometry=cine.camera_filter(x['camera'],x['offset'],width,height) if 'camera' in x else f'scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1'
                    f=f'[{idx}:v]fps=30,{geometry},format=yuva420p,trim=end_frame={n},setpts=PTS-STARTPTS'
                    if 'effects' in x:
                        finishing=effects.graph(x['effects'],x['offset'],n,width,height,i,tl.duration_frames(assets[x['asset']]['duration']))
                        if finishing:
                            incoming,parts,outgoing=finishing
                            filters.append(f+f'[{incoming}]');filters.extend(parts);f=f'[{outgoing}]null'
                    fi=x.get('fade_in',x['fade']);fo=x.get('fade_out',x['fade'])
                if fi:f+=f',fade=t=in:s=0:n={fi}:alpha=1'
                if fo:f+=f',fade=t=out:s={n-fo}:n={fo}:alpha=1'
                filters.append(f+f',setpts=PTS+{at}/30/TB[{label}]')
                filters.append(f'[{video}][{label}]overlay=eof_action=pass:repeatlast=0:enable=gte(t\\,{at}/30)*lt(t\\,{at+n}/30)[v{i+1}]');video=f'v{i+1}'
            elif x['kind']=='participant':
                shot=tmp/f'participant-{i}.mp4'
                participants.append({'id':x['id'],**live.render(base,x,assets,shot,width,height,cancel=cancel)})
                args+=['-i',str(shot)]
                filters.append(f'[{idx}:v]format=yuva420p,trim=end_frame={n},setpts=PTS-STARTPTS+{at}/30/TB[{label}]')
                filters.append(f'[{video}][{label}]overlay=eof_action=pass:repeatlast=0:enable=gte(t\\,{at}/30)*lt(t\\,{at+n}/30)[v{i+1}]');video=f'v{i+1}'
            elif x['kind']=='editorial':
                shot=tmp/f'editorial-{i}.mp4'
                editorial_layers.append({'id':x['id'],**editorial.render(base,x,shot,width,height,cancel=cancel)})
                args+=['-i',str(shot)]
                filters.append(f'[{idx}:v]format=yuva420p,trim=end_frame={n},setpts=PTS-STARTPTS+{at}/30/TB[{label}]')
                filters.append(f'[{video}][{label}]overlay=eof_action=pass:repeatlast=0:enable=gte(t\\,{at}/30)*lt(t\\,{at+n}/30)[v{i+1}]');video=f'v{i+1}'
            elif x['kind']=='tracked':
                folder=tmp/f'track-{i}'
                tracking.append({'id':x['id'],**tracked.write_frames(base,folder,x,width,height,cancel=cancel)})
                args+=['-framerate','30','-start_number','0','-i',str(folder/'%04d.png')]
                filters.append(f'[{idx}:v]format=rgba,trim=end_frame={n},setpts=PTS-STARTPTS+{at}/30/TB[{label}]')
                filters.append(f'[{video}][{label}]overlay=eof_action=pass:repeatlast=0:enable=gte(t\\,{at}/30)*lt(t\\,{at+n}/30)[v{i+1}]');video=f'v{i+1}'
            else:
                if x['kind'] in ('music','stem'):args+=['-ss',f"{x['offset']/30:.9f}",'-i',media(x['asset'])]
                else:
                    path=tmp/f'sfx-{i}.wav';a=array.array('h',edit.synth_sfx(x['effect']))
                    if sys.byteorder=='big':a.byteswap()
                    with wave.open(str(path),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(edit.SFX_RATE);w.writeframes(a.tobytes())
                    args+=['-i',str(path)]
                f=f'[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=N/SR/TB,apad'
                if x['kind']=='sfx' and x.get('offset',0):f+=f',atrim=start_sample={x["offset"]*1600},asetpts=N/SR/TB'
                f+=f',atrim=end_sample={n*1600},volume={x["gain"]:.6f}'
                if x['kind'] in ('music','stem'):
                    if x['fade_in']:f+=f",afade=t=in:ss=0:ns={x['fade_in']*1600}"
                    if x['fade_out']:f+=f",afade=t=out:ss={(n-x['fade_out'])*1600}:ns={x['fade_out']*1600}"
                f+=f',adelay={at*1600}S:all=1,apad,atrim=end_sample={samples}[{label}]';filters.append(f)
                if x['kind']=='music' and x['duck']:music.append(label)
                else:audio.append(label)
            idx+=1
        for i,t in enumerate(state['transitions']):
            a,h=t['at'],t['half'];label=f't{i}'
            filters.append(f'[{video}]fade=t=out:st={(a-h)/30:.9f}:d={h/30:.9f}:enable=gte(t\\,{a-h}/30)*lt(t\\,{a}/30),fade=t=in:st={a/30:.9f}:d={h/30:.9f}:enable=gte(t\\,{a}/30)*lt(t\\,{a+h}/30)[{label}]');video=label
        voice='voice'
        if music:
            filters.append('[voice]asplit=2[voiceout][key]');voice='voiceout'
            if len(music)>1:filters.append(''.join(f'[{x}]' for x in music)+f'amix=inputs={len(music)}:normalize=0[bed]');bed='bed'
            else:bed=music[0]
            filters.append(f'[{bed}][key]sidechaincompress=threshold=0.025:ratio=5:attack=20:release=250[ducked]');audio.append('ducked')
        mix=[voice]+audio
        filters.append(''.join(f'[{x}]' for x in mix)+f'amix=inputs={len(mix)}:normalize=0,alimiter=limit=0.95:level=0:latency=1,aresample=48000,apad,atrim=end_sample={samples},asetpts=N/SR/TB[aout]')
        analog_report=None
        if 'analog_ritual' in state:
            extra,parts,video,analog_report=analog.graph(state,video,idx,width,height,tmp);args+=extra;filters.extend(parts)
        if caption_ass:
            if not isinstance(caption_ass,str) or len(caption_ass)>4_000_000:raise ValueError('Invalid internal caption payload')
            (tmp/'captions.ass').write_text(caption_ass,encoding='utf-8')
            filters.append(f'[{video}]ass=filename=captions.ass[captioned]');video='captioned'
        if copy_picture:filters.pop(0)
        else:filters.append(f'[{video}]format=yuv420p,trim=end_frame={total},settb=1/30,setpts=N[vout]')
        out=tmp/'mix.mov';graph=tmp/'graph.txt';graph.write_text(';'.join(filters),encoding='utf-8')
        # Only the final H.264 encode can be accelerated. Base decoding,
        # compositing and the audio mix remain on CPU. Reuse the app's real
        # encoder probe; an advertised codec is not a working GPU.
        installed=perf.available_gpu_encoders() if encoder!='cpu' and not copy_picture else ()
        selected=perf.choose_encoder(encoder,installed);fallback=''
        if encoder=='gpu' and selected=='libx264' and not copy_picture:fallback='No working hardware encoder detected'
        cpu_args=['-c:v','libx264','-crf','18','-preset','veryfast','-threads','2']
        def encode(codec):
            opts=cpu_args if codec=='libx264' else perf.encode_args(codec,'quality',width,height,2)
            run([*args,'-filter_complex_threads','1',*edit.graph_file_args(str(graph)),'-map','[vout]','-map','[aout]',*opts,'-c:a','pcm_f32le','-r','30','-fps_mode','cfr','-video_track_timescale','30000','-movie_timescale','48000','-movflags','+faststart',str(out)],cancel,**({'cwd':tmp} if caption_ass else {}))
        try:
            if copy_picture:
                selected='copy'
                run([*args,'-filter_complex_threads','1',*edit.graph_file_args(str(graph)),'-map','0:v:0','-map','[aout]','-c:v','copy','-c:a','pcm_f32le','-video_track_timescale','30000','-movie_timescale','48000','-movflags','+faststart',str(out)],cancel)
            else:encode(selected)
        except RuntimeError as exc:
            cancel()
            if selected in ('libx264','copy'):raise
            fallback=f'{selected} failed during sequence encoding; retried on CPU'
            out.unlink(missing_ok=True);selected='libx264';encode(selected)
        cancel();delivery=tmp/'result.mp4';headroom=deliver_headroom(out,delivery,total,run,cancel)
        review=quality.verify(delivery,total,width,height);seq.validate(state,assets);publish_staged(delivery,target);progress(100)
        return {"encoder":selected,"fallback":fallback,"gpu_scope":"No picture re-encode" if copy_picture else "Final H.264 encoding only","review":review,"headroom":headroom,"base_reused":reusable is not None,"tracking":tracking,"participants":participants,"editorial":editorial_layers,**({"analog_ritual":analog_report} if analog_report else {})}
