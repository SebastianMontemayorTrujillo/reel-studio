"""Build a single FFmpeg graph. Only validated numbers and known filters enter it."""

import os
import shutil
import subprocess
from dataclasses import replace
from heapq import nlargest
from pathlib import Path

from render_plan import FPS, dimensions

SAMPLES = 48000 // FPS
EXTRA_INPUTS = 7
MIN_GAP = 8 * FPS
HANDLE = FPS // 2
LOOK = {
    "original": "null",
    "mono": "hue=s=0",
    "warm": "colorbalance=rm=0.08:bm=-0.08",
    "vivid": "eq=saturation=1.28:contrast=1.06",
}


class Graph:
    def __init__(self):
        self.lines = []

    def add(self, inputs, filters, count=1):
        names = [f"[f{len(self.lines)}_{i}]" for i in range(count)]
        self.lines.append(inputs + filters + "".join(names))
        return names if count > 1 else names[0]

    def split(self, stream, count, audio=False):
        if count == 1:
            return [stream]
        return self.add(stream, ("asplit=" if audio else "split=") + str(count), count)


def windows(segment, budget):
    """Spend a bounded number of extra inputs on the largest gaps in this clip."""
    spans = segment.spans
    if not segment.sparse or spans == [(0, round(segment.length * FPS))] or (segment.audio and not budget):
        return [segment]
    # Reserve an input for continuous audio when seeking the picture.
    budget -= int(segment.audio)
    gaps = ((right[0] - left[1], i) for i, (left, right) in enumerate(zip(spans, spans[1:]), 1))
    cuts = [0] + sorted(i for gap, i in nlargest(budget, gaps) if gap >= MIN_GAP) + [len(spans)]
    parts = []
    for i, j in zip(cuts, cuts[1:]):
        # Seek in whole seconds relative to the original clip to preserve fps
        # rounding. Leave a handle at both ends for the frame rate filter.
        offset = max(0, spans[i][0] - HANDLE) // FPS * FPS
        end = min(segment.length, (spans[j-1][1] + HANDLE) / FPS)
        local = [(a - offset, b - offset) for a, b in spans[i:j]]
        parts.append(replace(segment, start=segment.start + offset / FPS, length=end - offset / FPS,
                             spans=local, frames=sum(b - a for a, b in local)))
    return parts


def selection(segment):
    return "+".join(f"between(n,{a},{b-1})" for a, b in segment.spans)


def video_track(g, first, parts, segment, clip):
    # Select on a fixed frame grid before changing speed, scaling or branching.
    streams = []
    for idx, part in enumerate(parts, first):
        # Use the quantized end. Rounding again after a seek can lose a frame.
        length = part.spans[-1][1]
        filters = [f"fps={FPS}:start_time=0", "tpad=stop_mode=clone:stop=2",
                   f"trim=end_frame={length}"]
        if part.spans != [(0, length)]:
            filters.append(f"select='{selection(part)}'")
        if len(parts) > 1:
            filters.append("setpts=N")
        streams.append(g.add(f"[{idx}:V:0]", ",".join(filters)))
    filters = [f"concat=n={len(parts)}:v=1:a=0"] if len(parts) > 1 else []
    speed = clip.get("speed", 1)
    if speed != 1:
        filters += ["settb=1/90000", f"setpts=N*{90000 // FPS}/{speed}", f"fps={FPS}",
                    "tpad=stop_mode=clone:stop=2", f"trim=end_frame={segment.frames}"]
    # Restore the constant rate after setpts for xfade, before fitting the picture.
    filters += [f"settb=1/{FPS}", "setpts=N", f"fps={FPS}",
                "scale='trunc(iw*if(gt(sar,0),sar,1)/2)*2':ih", "setsar=1",
                LOOK[clip.get("look", "original")]]
    return g.add("".join(streams), ",".join(filters))


def audio_track(g, idx, segment, clip):
    samples = segment.frames * SAMPLES
    if not segment.audio:
        return g.add("", f"anullsrc=r=48000:cl=stereo,atrim=end_sample={samples}")
    # Use the same sample format for continuous and separately decoded audio.
    filters = ["aresample=48000:async=1:first_pts=0", "aformat=sample_fmts=flt:channel_layouts=stereo"]
    length = segment.spans[-1][1]
    if segment.spans != [(0, round(segment.length * FPS))]:
        # Match every audio packet to one video frame, including partial or delayed tracks.
        filters += [f"apad=whole_len={length*SAMPLES}", f"atrim=end_sample={length*SAMPLES}",
                    f"asetnsamples=n={SAMPLES}", f"aselect='{selection(segment)}'", "asetpts=N/SR/TB"]
    if clip.get("speed", 1) != 1:
        # atempo reads ahead, so stop it from mixing in audio past the out point.
        filters += [f"atrim=end_sample={length*SAMPLES}", f"atempo={clip['speed']}"]
    filters += [f"apad=whole_len={samples}", f"atrim=end_sample={samples}", "asetpts=N/SR/TB"]
    return g.add(f"[{idx}:a:0]", ",".join(filters))


def join(g, streams, plan, timeline, audio=False):
    if len(streams) == 1:
        return streams[0]
    if not timeline.overlap:
        return g.add("".join(streams), f"concat=n={len(streams)}:v={int(not audio)}:a={int(audio)}")
    edited = streams[0]
    length = timeline.segments[0].frames
    for stream, segment in zip(streams[1:], timeline.segments[1:]):
        length -= timeline.overlap
        if audio:
            effect = f"acrossfade=ns={timeline.overlap*SAMPLES}"
        else:
            effect = (f"xfade=transition={plan['transition']}:duration={timeline.overlap/FPS:.6f}"
                      f":offset={length/FPS:.6f}")
        edited = g.add(edited + stream, effect)
        length += segment.frames
    return edited


def soundtrack(g, plan, timeline, tracks, idx):
    voice = join(g, tracks, plan, timeline, audio=True) if tracks else None
    if "music" not in plan:
        return voice
    frames = plan.get("_full_frames", timeline.frames)
    duration = frames / FPS
    fade = min(0.6, duration / 3)
    bed = g.add(f"[{idx}:a:0]", "aresample=48000,aformat=channel_layouts=stereo,"
                f"atrim=end_sample={frames*SAMPLES},asetpts=N/SR/TB,"
                f"volume={plan['music_db']}dB,afade=t=out:st={duration-fade:.6f}:d={fade:.6f}")
    if voice:
        return g.add(voice + bed, "amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.96:latency=1")
    return bed


def fit(g, stream, w, h, clip):
    focus = clip.get("focus", 0.5)
    # Crop first to avoid scaling a whole panorama just to throw away the sides.
    crop = (f"crop=w='min(iw,ih*{w}/{h})':h='min(ih,iw*{h}/{w})':"
            f"x=(iw-ow)*{focus}:y=(ih-oh)*{focus}")
    if clip.get("fit") == "blur":
        bg, fg = g.split(stream, 2)
        # Defocus at quarter resolution. Preserve the entire foreground frame.
        bg = g.add(bg, f"{crop},scale={w//8*2}:{h//8*2},gblur=sigma=9,scale={w}:{h},setsar=1")
        fg = g.add(fg, f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1")
        stream = g.add(bg + fg, "overlay=(W-w)/2:(H-h)/2:shortest=1")
    else:
        stream = g.add(stream, f"{crop},scale={w}:{h},setsar=1")
    # video_track already sets the frame rate. Resampling after overlay can drop its last frame.
    return g.add(stream, "format=yuv420p")


def picture(g, plan, timeline, sources, w, h, captions):
    tracks = [fit(g, src, w, h, clip) for src, clip in zip(sources, plan["clips"])]
    edited = join(g, tracks, plan, timeline)
    if len(tracks) > 1:
        # Rebuild the frame clock after transitions and single-frame cuts.
        edited = g.add(edited, f"settb=1/{FPS},setpts=N,fps={FPS}")
    for item, src, seg in zip(plan["overlays"], sources[len(tracks):], timeline.layers):
        inset = item.get("layout") == "inset"
        size = (w // 5 * 2, h // 5 * 2) if inset else (w, h)
        layer = fit(g, src, *size, {})
        at = round(item["at"] * FPS)
        layer = g.add(layer, f"setpts=PTS+{at}/{FPS}/TB")
        pos = "x=W-w-W*0.05:y=H*0.08" if inset else "x=0:y=0"
        edited = g.add(edited + layer, f"overlay={pos}:eof_action=pass:"
                       f"enable='between(n,{at},{at+seg.frames-1})'")
    if captions:
        # libass expresses sizes and margins in script units (288 high).
        size = 13 if h > w else 18
        style = f"Bold=1,FontSize={size},Outline=1,Shadow=0,Alignment=2,MarginV=55"
        subtitles = f"subtitles={captions}:force_style='{style}'"
        if "_full_frames" in plan:
            # Hard cuts already have a 1/FPS time base. Let libass see the
            # original frame number, then restore zero-based output time.
            subtitles = f"setpts=PTS+{plan['range_frames'][0]},{subtitles},setpts=PTS-STARTPTS,fps={FPS}"
        edited = g.add(edited, subtitles)
    return g.add(edited, "format=yuv420p")


def source_input(path, start, length, *, preroll=False):
    # Keep the frame visible at the cut. Input -t would count keyframe preroll
    # against the clip length, so the graph trims these inputs instead.
    if preroll:
        timing = ["-noaccurate_seek", "-ss", f"{start:.9f}"]
    else:
        timing = ["-ss", f"{start:.9f}", "-t", f"{length:.9f}"]
    return ["-threads", "2", *timing, "-protocol_whitelist", "file", "-i", path]


def filter_script_option():
    # Probe the installed build. Older FFmpeg needs a dedicated file option.
    options = subprocess.run(["ffmpeg", "-hide_banner", "-h", "long"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if options.returncode:
        raise RuntimeError("Cannot read FFmpeg options. Check the FFmpeg installation.")
    if b"-filter_complex_script" in options.stdout.split():
        return "-filter_complex_script"
    return "-/filter_complex"


def command(plan, timeline, outputs, scratch):
    g = Graph()
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-xerror",
           "-filter_complex_threads", "2"]
    if os.environ.get("REEL_STUDIO_PROGRESS") == "1":
        cmd += ["-progress", "pipe:1", "-nostats"]
    sources, voices = [], []
    clips = plan["clips"] + plan["overlays"]
    idx, budget = 0, EXTRA_INPUTS
    for i, (seg, clip) in enumerate(zip(timeline.segments + timeline.layers, clips)):
        parts = windows(seg, budget)
        budget -= len(parts) - 1
        preroll = clip.get("start", 0) > 0
        for part in parts:
            # Sparse windows already have handles around the requested frames.
            cmd += source_input(clip["file"], part.start, part.length,
                                preroll=preroll and part.start == seg.start)
        sources.append(g.split(video_track(g, idx, parts, seg, clip), len(outputs)))
        voice_idx = idx
        idx += len(parts)
        if timeline.audio and i < len(timeline.segments):
            if seg.audio and (len(parts) > 1 or parts[0].start != seg.start):
                # Seeking can change AAC noise synthesis. Decode audio only from
                # the original start, through the last keep and its postroll.
                end = min(seg.length, (seg.spans[-1][1] + HANDLE) / FPS)
                cmd += ["-vn"] + source_input(clip["file"], seg.start, end, preroll=preroll)
                voice_idx = idx
                idx += 1
                budget -= 1
            voices.append(audio_track(g, voice_idx, seg, clip))
    if "music" in plan:
        cmd += ["-stream_loop", "-1", "-protocol_whitelist", "file", "-i", plan["music"]]
    captions = None
    if "captions" in plan:
        # Keep arbitrary user paths (including Windows drive letters) out of filter syntax.
        captions = "captions" + Path(plan["captions"]).suffix.lower()
        shutil.copyfile(plan["captions"], scratch / captions)
    audio = soundtrack(g, plan, timeline, voices, idx)
    start, end = plan.get("_range", (0, timeline.frames))
    # A music-only bed can keep its original loop and fade while picture seeks.
    full_bed = "music" in plan and "_full_frames" in plan
    if full_bed:
        start, end = plan["range_frames"]
    if audio and (plan.get("_range") or full_bed):
        audio = g.add(audio, f"atrim=start_sample={start*SAMPLES}:end_sample={end*SAMPLES},asetpts=PTS-STARTPTS")
    tracks = g.split(audio, len(outputs), audio=True) if audio else None
    cmd += [filter_script_option(), "filters.txt"]
    draft = plan["quality"] == "draft"
    for idx, (aspect, dest) in enumerate(outputs.items()):
        w, h = dimensions(aspect, plan["quality"])
        stream = picture(g, plan, timeline, [variants[idx] for variants in sources], w, h, captions)
        if plan.get("_range"):
            stream = g.add(stream, f"trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS,fps={FPS}")
        cmd += ["-map", stream, "-c:v", "libx264", "-preset", "ultrafast" if draft else "veryfast",
                "-crf", "27" if draft else "18", "-threads:v", "2" if len(outputs) > 1 else "4"]
        if tracks:
            # Keep short exports consistent across changes to FFmpeg's default AAC coder.
            cmd += ["-map", tracks[idx], "-c:a", "aac", "-aac_coder", "twoloop",
                    "-b:a", "128k" if draft else "192k"]
        if (end - start) * 1000 % FPS:
            # MP4's default millisecond edit list can truncate the last AAC packet.
            cmd += ["-movie_timescale", "48000"]
        cmd += ["-map_metadata", "-1", "-movflags", "+faststart", str(dest)]
    (scratch / "filters.txt").write_text(";\n".join(g.lines), encoding="utf-8")
    return cmd
