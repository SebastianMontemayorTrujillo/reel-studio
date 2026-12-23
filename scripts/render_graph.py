"""Build a single FFmpeg graph. Only validated numbers and known filters enter it."""

import shutil
import subprocess
from pathlib import Path

from render_plan import FPS, dimensions

SAMPLES = 48000 // FPS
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


def video_track(g, idx, segment, clip):
    # Select on a fixed frame grid before scaling or branching for each destination.
    length = round(segment.length * FPS)
    filters = [f"fps={FPS}:start_time=0", "tpad=stop_mode=clone:stop=2",
               f"trim=end_frame={length}"]
    if segment.spans != [(0, length)]:
        filters.append(f"select='{selection(segment)}'")
    speed = clip.get("speed", 1)
    if speed != 1:
        filters += ["settb=1/90000", f"setpts=N*{90000 // FPS}/{speed}", f"fps={FPS}",
                    "tpad=stop_mode=clone:stop=2", f"trim=end_frame={segment.frames}"]
    # Restore the constant rate after setpts for xfade, before fitting the picture.
    filters += [f"settb=1/{FPS}", "setpts=N", f"fps={FPS}",
                "scale='trunc(iw*if(gt(sar,0),sar,1)/2)*2':ih", "setsar=1",
                LOOK[clip.get("look", "original")]]
    return g.add(f"[{idx}:V:0]", ",".join(filters))


def selection(segment):
    return "+".join(f"between(n,{a},{b-1})" for a, b in segment.spans)


def audio_track(g, idx, segment, clip):
    samples = segment.frames * SAMPLES
    if not segment.audio:
        return g.add("", f"anullsrc=r=48000:cl=stereo,atrim=end_sample={samples}")
    filters = ["aresample=48000:async=1:first_pts=0", "aformat=channel_layouts=stereo"]
    length = round(segment.length * FPS)
    if segment.spans != [(0, length)]:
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


def soundtrack(g, plan, timeline):
    voice = None
    if timeline.audio:
        tracks = [audio_track(g, i, seg, clip)
                  for i, (seg, clip) in enumerate(zip(timeline.segments, plan["clips"]))]
        voice = join(g, tracks, plan, timeline, audio=True)
    if "music" not in plan:
        return voice
    idx = len(timeline.segments) + len(timeline.layers)
    duration = timeline.frames / FPS
    fade = min(0.6, duration / 3)
    bed = g.add(f"[{idx}:a:0]", "aresample=48000,aformat=channel_layouts=stereo,"
                f"atrim=end_sample={timeline.frames*SAMPLES},asetpts=N/SR/TB,"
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
        edited = g.add(edited, f"subtitles={captions}:force_style='{style}'")
    return g.add(edited, "format=yuv420p")


def source_input(path, start, length):
    # Keep the frame visible at the cut. Input -t would count keyframe preroll
    # against the clip length, so the graph trims these inputs instead.
    if start:
        timing = ["-noaccurate_seek", "-ss", f"{start:.9f}"]
    else:
        timing = ["-ss", "0", "-t", f"{length:.9f}"]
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
    sources = []
    clips = plan["clips"] + plan["overlays"]
    for idx, (seg, clip) in enumerate(zip(timeline.segments + timeline.layers, clips)):
        cmd += source_input(clip["file"], seg.start, seg.length)
        sources.append(g.split(video_track(g, idx, seg, clip), len(outputs)))
    if "music" in plan:
        cmd += ["-stream_loop", "-1", "-protocol_whitelist", "file", "-i", plan["music"]]
    captions = None
    if "captions" in plan:
        # Keep arbitrary user paths (including Windows drive letters) out of filter syntax.
        captions = "captions" + Path(plan["captions"]).suffix.lower()
        shutil.copyfile(plan["captions"], scratch / captions)
    audio = soundtrack(g, plan, timeline)
    tracks = g.split(audio, len(outputs), audio=True) if audio else None
    cmd += [filter_script_option(), "filters.txt"]
    draft = plan["quality"] == "draft"
    for idx, (aspect, dest) in enumerate(outputs.items()):
        w, h = dimensions(aspect, plan["quality"])
        stream = picture(g, plan, timeline, [variants[idx] for variants in sources], w, h, captions)
        cmd += ["-map", stream, "-c:v", "libx264", "-preset", "ultrafast" if draft else "veryfast",
                "-crf", "27" if draft else "18", "-threads:v", "2" if len(outputs) > 1 else "4"]
        if tracks:
            # Keep short exports consistent across changes to FFmpeg's default AAC coder.
            cmd += ["-map", tracks[idx], "-c:a", "aac", "-aac_coder", "twoloop",
                    "-b:a", "128k" if draft else "192k"]
        cmd += ["-map_metadata", "-1", "-movflags", "+faststart", str(dest)]
    (scratch / "filters.txt").write_text(";\n".join(g.lines), encoding="utf-8")
    return cmd
