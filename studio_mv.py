"""Auto music-video editor: cut your footage to the beat of a song.

Pure Python plus FFmpeg. studio_beat finds the cuts; this module chooses which footage goes in each one and builds
the render. Footage is used in order (a clip's later cuts always come from later in that clip), which keeps FFmpeg
reading each file once from start to finish instead of buffering.
"""
from __future__ import annotations

import math
import random
from pathlib import Path

import studio_edit as edit

MAX_PASSES = 6  # times one file may be re-opened for a second run through its footage


def motion_level(activity: list[float], start: float, length: float) -> float:
    if not activity:
        return 0.0
    a, b = max(0, int(start)), min(len(activity), max(int(start) + 1, int(math.ceil(start + length))))
    chunk = activity[a:b]
    return sum(chunk) / len(chunk) if chunk else 0.0


def pick_segments(cuts: list[dict], sources: list[dict], seed: int = 7) -> tuple[list[dict], list[dict]]:
    """Footage for every cut. `sources` are {"path", "duration", "activity": per-second motion or []}.

    Returns (segments, passes). A pass is one run through a file; passes are what become FFmpeg inputs. Never uses
    the same file for two cuts in a row (when there are two or more), spreads use evenly, and prefers livelier
    moments within a few seconds of where it left off.
    """
    rng = random.Random(seed)
    cursor = [0.0] * len(sources)
    pass_no = [0] * len(sources)
    uses = [0] * len(sources)
    passes: dict[tuple[int, int], dict] = {}
    segments: list[dict] = []
    last = -1
    for cut in cuts:
        length = max(.12, cut["end"] - cut["start"])
        order = sorted(range(len(sources)), key=lambda i: (uses[i] + rng.random() * .5))
        choices = [i for i in order if i != last] or order
        if cut.get("rural_role"):
            from studio_mv_rural import source_rank
            choices.sort(key=lambda i: (source_rank(sources[i],cut["rural_role"]),uses[i]))
        pick = choices[0]
        src = sources[pick]
        dur = float(src["duration"])
        room = dur - length - .05
        if room < 0:  # footage shorter than this cut: play it all and hold the last frame
            start, hold = 0.0, length - dur
            pass_no[pick] += 1
        else:
            hold = 0.0
            if cursor[pick] > room:  # ran out of footage: start another pass from near the beginning
                if pass_no[pick] + 1 >= MAX_PASSES:
                    cursor[pick] = 0.0
                    pass_no[pick] = MAX_PASSES - 1
                else:
                    pass_no[pick] += 1
                    cursor[pick] = rng.uniform(0, min(1.0, room))
            best, best_level = cursor[pick], -1.0
            s = cursor[pick]
            while s <= min(room, cursor[pick] + 3.0):
                level = motion_level(src.get("activity") or [], s, length)
                if level > best_level + 1e-9:
                    best, best_level = s, level
                s += 1.0
            start = min(best, room)
            cursor[pick] = start + length + .3
        key = (pick, pass_no[pick])
        passes.setdefault(key, {"source": pick, "path": src["path"], "first": start})
        passes[key]["first"] = min(passes[key]["first"], start)
        segments.append({"pass": key, "source": pick, "start": round(start, 3), "length": round(length, 3), "hold": round(hold, 3),
                         "flash": bool(cut.get("flash")), "strong": bool(cut.get("strong")), "direction_settings":cut.get("direction_settings")})
        uses[pick] += 1
        last = pick
    return segments, [{"key": k, **v} for k, v in sorted(passes.items())]


def build_mv_render(song: Path, segments: list[dict], passes: list[dict], out_w: int, out_h: int, fps: int, output: Path,
                    encode: list[str], *, duration: float, ass_name: str | None = None, seed: int = 7,
                    script_name: str = "mv_graph.txt", direction: dict | None = None, emblem_events=None, emblem_images=None, audio_copy=False, lyric_ass_name: str | None = None) -> tuple[list[str], str, float]:
    """One FFmpeg pass: every cut trimmed from its footage, punched in on strong beats, white-flashed at the drops."""
    import studio_mv_direction as directions
    direction = direction or directions.resolve()
    settings = direction['settings']
    legacy = direction['legacy']
    rng = random.Random(seed + 1)
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostats", "-nostdin", "-progress", "pipe:1", "-y", "-i", str(song)]
    parts: list[str] = []
    index_of: dict[tuple, int] = {}
    preserve_frame=any(s.get('performance') for s in segments)
    per_pass = {p["key"]: [i for i, s in enumerate(segments) if s["pass"] == p["key"]] for p in passes}
    for n, p in enumerate(passes, start=1):
        ss = max(0.0, p["first"] - .3)
        args += ["-ss", f"{ss:.3f}", "-i", str(p["path"])]
        index_of[p["key"]] = n
        users = per_pass[p["key"]]
        outs = "".join(f"[r{n}_{j}]" for j in range(len(users)))
        base = (f"[{n}:v]fps={fps},scale={out_w}:{out_h}:force_original_aspect_ratio=increase:flags=bicubic,crop={out_w}:{out_h},"
                f"setsar=1,format=yuv420p")
        if preserve_frame:
            base=(f"[{n}:v]fps={fps},scale={out_w}:{out_h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=bicubic,pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p")
        if segments[users[0]].get('tone')=='recover':
            base+=",hqdn3d=2.5:5:4:8,curves=all='0/0 0.025/0.009 0.075/0.075 0.15/0.22 0.3/0.45 0.55/0.68 1/1',format=yuv420p"
        parts.append(base + (f",split={len(users)}{outs}" if len(users) > 1 else f"[r{n}_0]"))
    seen: dict[tuple, int] = {}
    labels = []
    for k, seg in enumerate(segments):
        n = index_of[seg["pass"]]
        j = seen.get(seg["pass"], 0)
        seen[seg["pass"]] = j + 1
        ss = max(0.0, next(p for p in passes if p["key"] == seg["pass"])["first"] - .3)
        a = seg["start"] - ss
        chain = [f"trim=start={a:.3f}:end={a + seg['length'] - seg['hold']:.3f}", "setpts=PTS-STARTPTS"]
        if seg.get("clock_locked"):
            chain=[f"trim=start_frame={round(a*fps)}:end_frame={round((a+seg['length'])*fps)}","setpts=PTS-STARTPTS"]
        if seg["hold"] > .02:
            chain.append(f"tpad=stop_mode=clone:stop_duration={seg['hold']:.3f}")
        local=seg.get('direction_settings') or settings
        if seg.get('tone')=='recover' and direction['grade']=='auto':local=dict(local,contrast=min(local['contrast'],1.045),brightness=max(local['brightness'],0.0))
        use_legacy=legacy and not seg.get('direction_settings')
        if use_legacy:zoom = 1.14 if seg["strong"] else (1.06 if rng.random() < .35 else 1.0)
        else:zoom=1+local['zoom'] if seg['strong'] else (1+local['secondary_zoom'] if rng.random()<local['punch'] else 1.0)
        treatment=seg.get('performance')
        if treatment:zoom=1.0
        if zoom > 1.0:
            fx, fy = rng.random(), rng.random()
            chain.append(f"scale=iw*{zoom}:ih*{zoom},crop={out_w}:{out_h}:(iw-{out_w})*{fx:.2f}:(ih-{out_h})*{fy:.2f}")
        chain.append("setsar=1")  # zooming nudges the pixel aspect ratio and concat refuses mismatches
        if not use_legacy:chain.extend(directions.filters(local))
        if treatment=='wide' and direction['camera']!='off':
            iw=max(2,round(out_w*.88/2)*2);ih=max(2,round(out_h*.88/2)*2)
            chain.extend([f'scale={iw}:{ih}',f'pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:color=black','setsar=1'])
        elif treatment=='echo' and direction['accents']!='off':
            chain.append("tmix=frames=3:weights='3 2 1'")
        if seg["flash"] and treatment not in ('wide','hold'):
            if use_legacy:chain.append("fade=t=in:st=0:d=0.09:color=white")
            elif local["accent"]>0:
                chain.append(f"eq=brightness='{local['accent']:.6f}*max(0,1-t/0.12)':eval=frame")
        parts.append(f"[r{n}_{j}]" + ",".join(chain) + f"[v{k}]")
        labels.append(f"[v{k}]")
    tail = "".join(",ass=" + name for name in (ass_name,lyric_ass_name) if name)
    parts.append("".join(labels) + f"concat=n={len(segments)}:v=1:a=0[vc]")
    if emblem_events:
        from studio_mv_emblem import graph
        parts.append(f"[vc]format=yuv420p{tail}[vmusic]")
        last=graph(args,parts,'vmusic',emblem_events,emblem_images,fps,len(passes)+1)
        parts.append(f"[{last}]format=yuv420p[vout]")
    else:parts.append(f"[vc]format=yuv420p{tail}[vout]")
    args += [*edit.graph_file_args(script_name), "-map", "[vout]", "-map", "0:a", "-t", f"{duration:.3f}", "-r", str(fps), *encode,
             *(["-c:a","copy"] if audio_copy else ["-c:a","aac","-b:a","192k"]), "-movflags", "+faststart", str(output)]
    return args, ";".join(parts), duration

def validate_audio_copy(song):
    import json,subprocess
    try:
        r=subprocess.run(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=codec_name','-of','json',str(song)],capture_output=True,text=True,timeout=15)
        codec=json.loads(r.stdout)['streams'][0]['codec_name'] if r.returncode==0 else None
    except (OSError,subprocess.TimeoutExpired,ValueError,IndexError,KeyError):codec=None
    if codec not in ('aac','alac','mp3'):raise ValueError('Exact audio copy requires a compatible AAC, ALAC or MP3 stream and FFprobe; choose normal export for other formats')
    return codec


def restore_audio(video,song,duration):
    import subprocess
    validate_audio_copy(song)
    video=Path(video);temp=video.with_name(video.stem+'-audio-copy.mp4')
    try:
        r=subprocess.run(['ffmpeg','-v','error','-nostdin','-y','-i',str(video),'-i',str(song),'-map','0:v:0','-map','1:a:0','-c','copy','-t',f'{duration:.6f}','-movflags','+faststart',str(temp)],capture_output=True,timeout=180)
        if r.returncode or not temp.is_file():raise RuntimeError('Audio copy failed; no re-encoded audio substituted')
        temp.replace(video)
    finally:temp.unlink(missing_ok=True)
