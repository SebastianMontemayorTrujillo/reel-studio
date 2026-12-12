"""Detect dead space on the first audio track and produce complementary CUT/KEEP spans.

  python scripts/silences.py "<clip>" --threshold -30 --min-silence 0.5
  python scripts/silences.py "<clip>" --min-silence 0.3 --padding 0.08 --json

Times are seconds on the source timeline. Requires ffmpeg and ffprobe on PATH.
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()


def mmss(seconds: float) -> str:
    m, cs = divmod(round(seconds * 100), 6000)
    return f"{m:02d}:{cs / 100:05.2f}"


def _run(cmd):
    try:
        result = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace")
    except FileNotFoundError as exc:
        raise RuntimeError(f"{cmd[0]} is not on PATH.") from exc
    if result.returncode:
        detail = result.stderr.strip().splitlines()[-1:] or ["unknown error"]
        raise RuntimeError(f"{cmd[0]} failed: {detail[0]}")
    return result


def _probe_duration(src):
    result = _run([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_entries",
        "stream=codec_type,duration:format=duration", "-of", "json", str(src),
    ])
    info = json.loads(result.stdout)
    streams = info.get("streams", [])
    if not any(s["codec_type"] == "audio" for s in streams):
        raise ValueError(f"{src.name} has no audio track. Skip silence trimming.")
    # Audio encoders can add a few extra samples beyond the final video frame.
    video = next((s for s in streams if s["codec_type"] == "video"), {})
    duration = float(video.get("duration") or info.get("format", {}).get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"Cannot determine a positive duration for {src.name}.")
    return duration


# Ignore unrelated text (e.g. a clip title containing "silence_start").
_EVENT = re.compile(r"^\[(?:Parsed_)?silencedetect[^\]]*\]\s*silence_(start|end):\s*(\S+)", re.M)


def _gaps(log, duration):
    """Pair events in order and reject ambiguous output rather than cutting speech."""
    start = None
    previous_end = 0
    for event, token in _EVENT.findall(log):
        point = float(token)
        if not math.isfinite(point):
            raise ValueError("Non-finite silence timestamp.")
        # Filter timestamps are sample-aligned. The container duration may not be.
        point = max(0.0, min(duration, point))
        if event == "start":
            if start is not None or point < previous_end:
                raise ValueError("Overlapping silent gaps reported by ffmpeg.")
            start = point
        else:
            if start is None or point < start:
                raise ValueError("Unmatched silence end reported by ffmpeg.")
            if duration - point < 0.0001:
                point = duration
            yield start, point
            previous_end = point
            start = None
    if start is not None:  # Older ffmpeg can omit the final end marker at EOF.
        yield start, duration


def _spans(gaps, duration, min_silence, padding):
    """Leave a handle beside each spoken edge. Never discard a short spoken span."""
    keep, cut = [], []
    cursor = 0.0
    for start, end in gaps:
        if end - start + 0.000001 < min_silence and (start > 0 or end < duration):
            continue
        left = round(start + padding, 6) if start > 0 else 0.0
        right = round(end - padding, 6) if end < duration else duration
        if right <= left:
            continue
        if left > cursor:
            keep.append([cursor, left])
        cut.append([left, right])
        cursor = right
    if cursor < duration:
        keep.append([cursor, duration])
    return {"duration": duration, "keep": keep, "cut": cut}


def detect_silences(video: Path, *, threshold_db=-30, min_silence=0.3, padding=0.08):
    """Return duration and lists of [start, end] seconds for keep and cut."""
    if not math.isfinite(threshold_db) or not -120 <= threshold_db <= 0:
        raise ValueError("threshold must be between -120 and 0 dB.")
    if not math.isfinite(min_silence) or min_silence < 0.001:
        raise ValueError("min-silence must be at least 0.001 seconds.")
    if not math.isfinite(padding) or padding < 0:
        raise ValueError("padding must be finite and non-negative.")
    src = (PROJECT_ROOT / video).resolve()
    if not src.is_file():
        raise ValueError(f"clip not found: {src}")
    duration = _probe_duration(src)
    # Decode audio only. Account for a delayed audio track and missing audio at
    # the tail so every reported timestamp belongs to the video timeline.
    # Short, entirely silent takes must never be treated as speech.
    window = min(min_silence, duration / 2)
    filters = (f"aresample=async=1:first_pts=0,apad=whole_dur={duration:.6f},"
               f"atrim=duration={duration:.6f},"
               f"silencedetect=noise={threshold_db}dB:d={window:.6f}")
    result = _run([
        "ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-xerror",
        "-abort_on", "empty_output", "-protocol_whitelist", "file", "-i", str(src), "-map", "0:a:0", "-vn",
        "-af", filters, "-f", "null", "-",
    ])
    return _spans(_gaps(result.stderr, duration), duration, min_silence, padding)


def main() -> None:
    parser = argparse.ArgumentParser(description="Report silent gaps (dead space) in a clip.")
    parser.add_argument("video", help="path to the clip")
    parser.add_argument("--threshold", type=float, default=-30.0,
                        help="silence noise floor in dB (default -30)")
    parser.add_argument("--min-silence", type=float, default=0.5,
                        help="minimum gap length before padding in seconds (default 0.5)")
    parser.add_argument("--padding", type=float, default=0.0,
                        help="seconds of silence to keep beside speech (default 0)")
    parser.add_argument("--json", action="store_true",
                        help="emit duration, keep and cut as JSON in seconds")
    args = parser.parse_args()
    try:
        result = detect_silences(Path(args.video), threshold_db=args.threshold,
                                 min_silence=args.min_silence, padding=args.padding)
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(f"error: {exc}")
    if args.json:
        print(json.dumps(result, allow_nan=False))
        return

    duration, cuts = result["duration"], result["cut"]
    total_silence = sum(end - start for start, end in cuts)
    print(f"# silences - {Path(args.video).name}")
    print(f"# threshold={args.threshold}dB  min-silence={args.min_silence}s  "
          f"padding={args.padding}s  duration={mmss(duration)}")
    print(f"# {len(cuts)} silent gaps, {total_silence:.1f}s of dead space "
          f"({total_silence / duration * 100:.0f}% of the clip)")
    print()
    print("## CUT these silent gaps (start -> end, duration)")
    for start, end in cuts:
        dur = end - start
        flag = "  <== BIG" if dur >= 1.0 else ""
        print(f"[{mmss(start)} -> {mmss(end)}]  {dur:4.2f}s{flag}")
    print()
    print("## KEEP these speech spans (trim the take to just these)")
    for start, end in result["keep"]:
        print(f"[{mmss(start)} -> {mmss(end)}]  {end - start:5.2f}s")
    if not result["keep"]:
        print("# No speech detected. Check the source and threshold before trimming.")


if __name__ == "__main__":
    main()
