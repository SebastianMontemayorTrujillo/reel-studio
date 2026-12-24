"""Render a local edit or montage to one or more MP4s with one FFmpeg invocation."""

import argparse
import errno
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from stat import S_ISREG

from render_graph import command
from render_plan import FITS, FPS, LOOKS, ROOT, TRANSITIONS, dimensions, load_plan, prepare, probe


def frame_range(value):
    start, _, end = value.partition(":")
    if not start.isdecimal() or not end.isdecimal():
        raise argparse.ArgumentTypeError("expected START:END in whole frames")
    return [int(start), int(end)]


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("videos", nargs="*", help="local clips in playback order")
    p.add_argument("--plan", help="JSON edit plan instead of positional videos")
    p.add_argument("-o", "--out", help="output .mp4, with aspect suffixes for multiple formats")
    p.add_argument("--dry-run", action="store_true", help="print editable, resolved plan without encoding")
    p.add_argument("--force", action="store_true", help="re-render and replace existing output files")
    p.add_argument("--range-frames", type=frame_range, metavar="START:END",
                   help="export edited frames from START up to but excluding END (30 fps)")
    p.add_argument("--quality", choices=("draft", "final"), help="quick preview or full size (default)")
    p.add_argument("--aspect", help="comma-separated 9:16 (default), 4:5, 1:1, 16:9")
    p.add_argument("--transition", choices=TRANSITIONS, help="between clips, default cut")
    p.add_argument("--transition-seconds", type=float, help="overlap in seconds (default 0.3)")
    p.add_argument("--music", help="local music track, looped and faded out")
    p.add_argument("--music-db", type=float, help="music gain in dB (-80 to 0, default -18)")
    p.add_argument("--captions", help="burn finished-timeline .srt or .vtt above all overlays")
    c = p.add_argument_group("apply to all clips, overriding individual plan fields")
    c.add_argument("--start", type=float, help="first source second to include")
    c.add_argument("--end", type=float, help="exclusive end in source seconds")
    c.add_argument("--remove-silence", action="store_true", default=None, help="cut pauses with 80 ms handles")
    c.add_argument("--speed", type=float, help="0.5 to 2, preserves voice pitch")
    c.add_argument("--mute", action="store_true", default=None, help="mute clip audio, keep music")
    c.add_argument("--fit", choices=FITS, help="cover (default) or full frame with blurred background")
    c.add_argument("--focus", type=float, help="crop position from left/top 0 to right/bottom 1 (default 0.5)")
    c.add_argument("--look", choices=LOOKS)
    args = p.parse_args()
    if not args.dry_run and not args.out:
        p.error("provide -o output.mp4 or use --dry-run")
    return args


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def fingerprint(plan, inputs):
    # A changed script or tool installation should invalidate old renders too.
    h = hashlib.sha256(json.dumps(plan, sort_keys=True, allow_nan=False).encode())
    for name in ("render.py", "render_plan.py", "render_graph.py", "silences.py"):
        h.update(Path(__file__).with_name(name).read_bytes())
    for tool in ("ffmpeg", "ffprobe"):
        binary = shutil.which(tool)
        if not binary:
            raise ValueError(f"{tool} is required on PATH")
        stat = Path(binary).stat()
        h.update(f"{binary}:{stat.st_size}:{stat.st_mtime_ns}".encode())
    for path in sorted(inputs):
        h.update(sha256(path).encode())
    return h.hexdigest()


def manifest(path):
    return path.with_suffix(".mp4.render.json")


def reusable(path, key, aspect):
    if not path.is_file() or not manifest(path).is_file():
        return False
    try:
        record = json.loads(manifest(path).read_text(encoding="utf-8"))
        return (isinstance(record, dict) and record.get("key") == key
                and record.get("aspect") == aspect and record.get("sha256") == sha256(path))
    except (OSError, ValueError):
        return False


def select_range(plan, timeline):
    """Narrow hard cuts before decoding. Trim time-dependent effects after composition."""
    start, end = plan.get("range_frames", (0, timeline.frames))
    if start == 0 and end == timeline.frames:
        return plan, timeline
    # Preserve limiter history when mixing a voice track with a music bed.
    if (timeline.overlap or timeline.layers or ("music" in plan and timeline.audio)
            or any(clip.get("speed", 1) != 1 for clip in plan["clips"])):
        return {**plan, "_range": (start, end)}, timeline

    # Preserve each source's original seek grid. The graph bounds decoding
    # around the remaining spans and pads silent sections of the full mix.
    clips, segments = [], []
    cursor = 0
    for clip, segment in zip(plan["clips"], timeline.segments):
        spans = []
        for a, b in segment.spans:
            left, right = max(start - cursor, 0), min(end - cursor, b - a)
            if left < right:
                spans.append((a + left, a + right))
            cursor += b - a
        if spans:
            clips.append(clip)
            segments.append(replace(segment, spans=spans, frames=sum(b - a for a, b in spans)))
    # Burn captions and fade music on the original timeline even when the
    # picture has already been trimmed to the selected frames.
    selected = {**plan, "clips": clips, "_full_frames": timeline.frames}
    return selected, replace(timeline, segments=segments, frames=end - start)


def prepare_output(plan):
    timeline = prepare(plan)
    start, end = plan.get("range_frames", (0, timeline.frames))
    if end > timeline.frames:
        raise ValueError(f"range_frames ends at {end} but the edited timeline has {timeline.frames} frames")
    return timeline, end - start


def verify(path, size, frames, audio_expected):
    video, audio, length = probe(path)
    expected = frames / FPS
    if (not video or video["codec_name"] != "h264" or video["pix_fmt"] != "yuv420p"
            or (video["width"], video["height"]) != size
            or int(video.get("nb_frames", 0)) != frames or video.get("avg_frame_rate") != f"{FPS}/1"
            or abs(length - expected) > 1 / FPS
            or bool(audio) != audio_expected
            or (audio and (audio["codec_name"] != "aac" or audio.get("sample_rate") != "48000" or
                           abs(float(audio.get("duration", 0)) - expected) > 0.06))):
        raise RuntimeError(f"Unexpected output streams or timing in {path.name} "
                           f"(expected {size}, {frames} frames, got {length:.3f}s)")


def publish(source, dest, force):
    if force:
        os.replace(source, dest)
        return
    try:
        os.link(source, dest)
    except OSError as exc:
        if exc.errno not in (errno.EPERM, errno.ENOSYS, errno.EOPNOTSUPP, errno.EXDEV):
            raise
        # Filesystems such as exFAT lack hard links. Reserve the name exclusively
        # and still move the complete file in one step on the same volume.
        with dest.open("xb"):
            pass
        try:
            os.replace(source, dest)
        except OSError:
            dest.unlink(missing_ok=True)
            raise


def export(args, plan):
    base = ROOT / args.out
    if base.suffix.lower() != ".mp4":
        raise ValueError("Output must end in .mp4")
    base = base.parent.resolve() / base.name
    inputs = {Path(c["file"]) for c in plan["clips"] + plan["overlays"]}
    inputs.update(Path(plan[k]) for k in ("music", "captions") if k in plan)
    if args.plan:
        inputs.add((ROOT / args.plan).resolve())
    ratios = plan["aspect"].split(",")
    outputs = {r: base if len(ratios) == 1 else base.with_name(f"{base.stem}-{r.replace(':', 'x')}.mp4")
               for r in ratios}
    identity = {p: p.stat() for p in inputs}
    for path in outputs.values():
        for dest in (path, manifest(path)):
            try:
                info = dest.lstat()
            except FileNotFoundError:
                continue
            # On case-insensitive volumes different paths can name the same input.
            if (not S_ISREG(info.st_mode) or info.st_nlink > 1 or
                    any(os.path.samestat(info, original) for original in identity.values())):
                raise ValueError(f"Output must be a distinct, regular file: {dest}")

    key = fingerprint(plan, inputs)
    pending = {}
    for aspect, path in outputs.items():
        if not args.force and reusable(path, key, aspect):
            print(f"Reused verified export: {path}", file=sys.stderr)
        elif not args.force and (path.exists() or manifest(path).exists()):
            raise ValueError(f"Existing output or sidecar for {path}. Choose another name or --force")
        else:
            pending[aspect] = path
    if not pending:
        return outputs

    timeline, frames = prepare_output(plan)
    graph_plan, graph_timeline = select_range(plan, timeline)
    base.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".render-", dir=base.parent) as tmp:
        scratch = Path(tmp).resolve()
        stage = {r: scratch / f"video-{i}.mp4" for i, r in enumerate(pending)}
        cmd = command(graph_plan, graph_timeline, stage, scratch)
        print(f"Rendering {frames/FPS:.2f}s in {', '.join(stage)}...", file=sys.stderr)
        progress = os.environ.get("REEL_STUDIO_PROGRESS") == "1"
        if progress:
            print(f"total_frames={frames}", flush=True)
        result = subprocess.run(cmd, cwd=scratch, stdout=None if progress else subprocess.PIPE,
                                stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        if result.returncode:
            raise RuntimeError(f"FFmpeg failed: {result.stderr.strip()[:1500]}")
        for aspect, path in stage.items():
            size = dimensions(aspect, plan["quality"])
            verify(path, size, frames, timeline.audio or "music" in plan)
            record = {"key": key, "sha256": sha256(path), "aspect": aspect, "size": size,
                      "frames": frames, "fps": FPS, "plan": plan}
            manifest(path).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

        for path, stat in identity.items():
            now = path.stat()
            if (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino) != (
                    now.st_mtime_ns, now.st_ctime_ns, now.st_size, now.st_ino):
                raise RuntimeError(f"Input changed during render: {path}")
        # Validate the entire batch first. A no-clobber link prevents racing another job.
        for aspect, dest in pending.items():
            for src, target in [(stage[aspect], dest), (manifest(stage[aspect]), manifest(dest))]:
                publish(src, target, args.force)
    return outputs


def main():
    args = parse_args()
    try:
        plan = load_plan(args)
        if args.dry_run:
            _, frames = prepare_output(plan)
            unit = "frame" if frames == 1 else "frames"
            print(f"Planned {frames} {unit}, {frames/FPS:.2f}s", file=sys.stderr)
            print(json.dumps(plan, indent=2, allow_nan=False))
        else:
            for path in export(args, plan).values():
                print(path)
    except (OSError, ValueError, OverflowError, RuntimeError) as exc:
        sys.exit(f"error: {exc}")


if __name__ == "__main__":
    main()
