"""Pull a still frame out of a reel export for use as a thumbnail / cover.

The `create-thumbnail` skill's frame hands. Sibling to fetch-image.py (which pulls
stills off the web); this pulls a still out of a LOCAL video you already shot.
Two jobs:

  candidates <video> [--n 8]   -> dump N evenly-spaced JPEG stills so the agent can
                                   Read them (image eyes) and pick the most expressive
                                   face frame (eyes open, mid-gesture, no blink/blur).
  at <video> <timestamp>       -> extract that ONE frame, full-res PNG, for compositing.

Frame extraction is ffmpeg under the hood, wrapped in Python so it runs inside the
reel-producer agent's Bash(python:*) scope (no raw-ffmpeg permission needed). ffmpeg +
ffprobe must be on your PATH (ytdl.py needs them too).

By default both modes write into a `_frames/` folder NEXT TO the video, so pointing at
`marketing/reels/<slug>/export.mp4` naturally files stills under
`marketing/reels/<slug>/_frames/` with no slug to pass. Override with -o.

Timestamps accept anything ffmpeg's -ss does: seconds (`7.5`), `mm:ss` (`0:07`), or
`hh:mm:ss`. The script prints saved absolute path(s) to stdout and dies with
`error: ...` on stderr.

Usage (run from your project root):
  python scripts/grab-frame.py candidates "marketing/reels/<slug>/export.mp4" --n 8
  python scripts/grab-frame.py at "marketing/reels/<slug>/export.mp4" 0:07 -o marketing/animations/<slug>/cover/_assets/face.png
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

# Output/anchor root: $REEL_STUDIO_ROOT if set, else the current working directory (your project).
PROJECT_ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()


def die(msg: str, code: int = 1) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def require_tool(name: str) -> "None":
    from shutil import which
    if which(name) is None:
        die(f"{name} is not on PATH. Install ffmpeg (it ships ffprobe too) and retry.")


def resolve_video(path_str: str) -> Path:
    """Accept a repo-relative or absolute path to the source video."""
    p = Path(path_str)
    if not p.is_absolute():
        # Try as given (cwd-relative), then relative to the repo root.
        cand = p if p.exists() else (PROJECT_ROOT / p)
        p = cand
    p = p.resolve()
    if not p.exists():
        die(f"video not found: {path_str}")
    if not p.is_file():
        die(f"not a file: {p}")
    return p


def probe_duration(video: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        die(f"ffprobe could not read {video.name}: {out.stderr.strip() or 'unknown error'}")
    try:
        dur = float(out.stdout.strip())
    except ValueError:
        die(f"ffprobe returned no duration for {video.name} (is it a video?)")
    if dur <= 0:
        die(f"{video.name} has zero duration")
    return dur


def secs_label(seconds: float) -> str:
    """0:07-style label for filenames -> '00m07s' (filename-safe, sorts right)."""
    total = int(round(seconds))
    return f"{total // 60:02d}m{total % 60:02d}s"


def extract_one(video: Path, timestamp, out: Path, png: bool) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    # -ss BEFORE -i = fast seek; -frames:v 1 = a single frame; -q:v 2 = high quality.
    cmd = ["ffmpeg", "-y", "-ss", str(timestamp), "-i", str(video),
           "-frames:v", "1"]
    if not png:
        cmd += ["-q:v", "2"]
    cmd += [str(out)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out.exists():
        die(f"ffmpeg failed to grab a frame at {timestamp}: "
            f"{res.stderr.strip().splitlines()[-1] if res.stderr.strip() else 'unknown error'}")
    return out.resolve()


def default_frames_dir(video: Path) -> Path:
    return video.parent / "_frames"


def do_candidates(args) -> "None":
    require_tool("ffmpeg")
    require_tool("ffprobe")
    video = resolve_video(args.video)
    n = max(1, args.n)
    dur = probe_duration(video)

    out_dir = Path(args.out).resolve() if args.out else default_frames_dir(video)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Evenly spaced across the middle of the clip, skipping the first/last ~8%
    # (intros/outros are usually a title card or a turn-away, not a good face).
    lo, hi = dur * 0.08, dur * 0.92
    if hi <= lo:  # very short clip: just sample the whole thing
        lo, hi = 0.0, dur
    if n == 1:
        stamps = [(lo + hi) / 2]
    else:
        step = (hi - lo) / (n - 1)
        stamps = [lo + step * i for i in range(n)]

    saved = []
    for i, t in enumerate(stamps, start=1):
        out = out_dir / f"cand_{i:02d}_{secs_label(t)}.jpg"
        extract_one(video, round(t, 2), out, png=False)
        saved.append((out, t))
        print(str(out))
        print(f"  at {secs_label(t)} ({round(t, 2)}s) "
              f"-> re-grab full-res with: at \"{args.video}\" {round(t, 2)}",
              file=sys.stderr)
    if not saved:
        die("no candidate frames were produced")
    print(f"\n{len(saved)} candidates in {out_dir}. Read them, pick the best face, "
          f"then run `at` at that timestamp.", file=sys.stderr)


def resolve_out(path_str: str) -> Path:
    """Resolve an output path: absolute as-is, else relative to cwd or the repo root."""
    p = Path(path_str)
    if p.is_absolute():
        return p
    # Anchor a bare relative path at the repo root so it lands where intended
    # regardless of cwd (the agent may run from elsewhere).
    return (PROJECT_ROOT / p).resolve()


def do_at(args) -> "None":
    require_tool("ffmpeg")
    video = resolve_video(args.video)
    if args.out:
        out = resolve_out(args.out)
        if out.suffix == "":
            out = out.with_suffix(".png")
    else:
        out = default_frames_dir(video) / f"pick_{secs_label(_ts_seconds(args.timestamp))}.png"
    # PNG (lossless) unless the caller explicitly asked for jpg/jpeg.
    png = out.suffix.lower() not in {".jpg", ".jpeg"}
    saved = extract_one(video, args.timestamp, out, png=png)
    print(str(saved))


def _ts_seconds(ts: str) -> float:
    """Best-effort seconds from a seconds / mm:ss / hh:mm:ss string (for naming only)."""
    ts = ts.strip()
    try:
        if ":" in ts:
            parts = [float(p) for p in ts.split(":")]
            secs = 0.0
            for p in parts:
                secs = secs * 60 + p
            return secs
        return float(ts)
    except ValueError:
        return 0.0


def main() -> "None":
    parser = argparse.ArgumentParser(
        description="Pull a still frame out of a local reel export for a thumbnail.",
    )
    sub = parser.add_subparsers(dest="mode", required=True)

    p_c = sub.add_parser("candidates", help="dump N evenly-spaced stills to pick from")
    p_c.add_argument("video", help="path to the reel export (mp4/mov), repo-relative ok")
    p_c.add_argument("--n", type=int, default=8, help="how many candidates (default 8)")
    p_c.add_argument("-o", "--out", default=None,
                     help="output dir (default: a _frames/ folder next to the video)")

    p_a = sub.add_parser("at", help="extract one full-res frame at a timestamp")
    p_a.add_argument("video", help="path to the reel export (mp4/mov), repo-relative ok")
    p_a.add_argument("timestamp", help="seconds (7.5), mm:ss (0:07), or hh:mm:ss")
    p_a.add_argument("-o", "--out", default=None,
                     help="output PNG path (default: _frames/pick_<ts>.png next to the video)")

    args = parser.parse_args()
    {"candidates": do_candidates, "at": do_at}[args.mode](args)


if __name__ == "__main__":
    main()
