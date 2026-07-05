"""Find dead space (silent gaps) in a clip so the reel-editing dead-space pass cuts on real
data, not guesswork.

The MVES SOP's #1 rule is "kill dead space aggressively." When a talking-head has long pauses
between words/sentences (thinking time, mic fumbles, not-looking-at-camera gaps), this runs
ffmpeg's silencedetect over the audio and prints every silent interval plus the speech segments
to KEEP between them. The agent maps the silences to cuts and the speech segments to trims.

Mirrors ytdl.py / transcribe.py: deterministic "hands" the reel-producer agent runs.

Usage (run from your project root):
  python scripts/silences.py "marketing/assets/talking-head/<clip>.MOV"
  python scripts/silences.py "<clip>" --threshold -30 --min-silence 0.5
  python scripts/silences.py "<clip>" --min-silence 0.35   # catch shorter gaps

--threshold  = noise floor in dB below which is "silence" (default -30; -35 = stricter/less silence,
               -25 = looser/more silence). Tune to the take's room tone.
--min-silence = minimum gap length in seconds to report (default 0.5). Lower to catch tighter pauses.

Prereq: ffmpeg must be on your PATH.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Output/anchor root: $REEL_STUDIO_ROOT if set, else the current working directory (your project).
PROJECT_ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()


def die(msg: str, code: int = 1) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def mmss(seconds: float) -> str:
    total = seconds
    m = int(total // 60)
    s = total - m * 60
    return f"{m:02d}:{s:05.2f}"


def run_silencedetect(src: Path, threshold: float, min_silence: float):
    """Return (silences, duration). silences = list of (start, end, dur) in seconds."""
    cmd = [
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(src),
        "-af", f"silencedetect=noise={threshold}dB:d={min_silence}",
        "-f", "null", "-",
    ]
    # silencedetect writes to stderr.
    proc = subprocess.run(cmd, capture_output=True, text=True)
    log = proc.stderr

    starts = [float(m) for m in re.findall(r"silence_start:\s*([0-9.]+)", log)]
    ends = re.findall(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)", log)
    dur_match = re.findall(r"Duration:\s*(\d+):(\d+):([0-9.]+)", log)
    duration = 0.0
    if dur_match:
        h, m, s = dur_match[0]
        duration = int(h) * 3600 + int(m) * 60 + float(s)

    silences = []
    for i, start in enumerate(starts):
        if i < len(ends):
            end, dur = float(ends[i][0]), float(ends[i][1])
        else:
            # trailing silence with no matching end -> runs to clip end
            end, dur = duration, max(0.0, duration - start)
        silences.append((start, end, dur))
    return silences, duration


def speech_segments(silences, duration):
    """Invert the silences into speech spans to KEEP."""
    segs = []
    cursor = 0.0
    for start, end, _ in silences:
        if start - cursor > 0.05:
            segs.append((cursor, start))
        cursor = end
    if duration - cursor > 0.05:
        segs.append((cursor, duration))
    return segs


def main() -> "None":
    parser = argparse.ArgumentParser(description="Report silent gaps (dead space) in a clip.")
    parser.add_argument("video", help="path to the clip")
    parser.add_argument("--threshold", type=float, default=-30.0,
                        help="silence noise floor in dB (default -30)")
    parser.add_argument("--min-silence", type=float, default=0.5,
                        help="min gap length in seconds to report (default 0.5)")
    args = parser.parse_args()

    src = Path(args.video)
    if not src.is_absolute():
        src = (PROJECT_ROOT / src).resolve()
    if not src.exists():
        die(f"clip not found: {src}")
    if not shutil.which("ffmpeg"):
        die("ffmpeg is not on PATH.")

    silences, duration = run_silencedetect(src, args.threshold, args.min_silence)
    keeps = speech_segments(silences, duration)
    total_silence = sum(d for _, _, d in silences)

    print(f"# silences - {src.name}")
    print(f"# threshold={args.threshold}dB  min-silence={args.min_silence}s  "
          f"duration={mmss(duration)}")
    print(f"# {len(silences)} silent gaps, {total_silence:.1f}s of dead space "
          f"({(total_silence / duration * 100 if duration else 0):.0f}% of the clip)")
    print()
    print("## CUT these silent gaps (start -> end, duration)")
    for start, end, dur in silences:
        flag = "  <== BIG" if dur >= 1.0 else ""
        print(f"[{mmss(start)} -> {mmss(end)}]  {dur:4.2f}s{flag}")
    print()
    print("## KEEP these speech spans (trim the take to just these)")
    for start, end in keeps:
        print(f"[{mmss(start)} -> {mmss(end)}]  {end - start:5.2f}s")


if __name__ == "__main__":
    main()
