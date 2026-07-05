"""Transcribe a raw talking-head into a script.md-shaped spine for the reel pipeline.

The reel-producer agent's transcription hands. When a take is UNSCRIPTED, the reel-editing
MVES SOP still needs the spoken words as text up front to plan the edit: caption chunks,
b-roll beats, the first-5s hyper-cut. This runs faster-whisper locally over the video and
emits an ordered, timestamped script the agent can slot b-roll and captions against.

This is the planning transcript (decoupled from Vyra). At assembly, Vyra/CapCut auto-caption
renders the on-screen caption LAYER; this file just gives the agent the words + timing.

Output shape (a `script.md`): one line per spoken segment, each tagged with a `[mm:ss]`
beat marker so build.md can reference real timestamps.

Prereqs: faster-whisper (pip install faster-whisper) and ffmpeg on your PATH.
The `base.en` model auto-downloads on first run and is cached.

Usage (run from your project root):
  python scripts/transcribe.py "marketing/assets/_inbox/7-1-2026.MOV"
  python scripts/transcribe.py "<video>" --out marketing/reels/2026-07-01-slug/script.md
  python scripts/transcribe.py "<video>" --model small.en

Note: whisper accuracy on fast/unscripted/noisy speech isn't perfect. Skim the transcript
before it becomes on-screen captions.
"""

import argparse
import os
import sys
from pathlib import Path

# Output/anchor root: $REEL_STUDIO_ROOT if set, else the current working directory (your project).
PROJECT_ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()


def die(msg: str, code: int = 1) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def mmss(seconds: float) -> str:
    """Seconds -> mm:ss beat marker (minutes can exceed 59 for long takes)."""
    total = int(round(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


def render_script(segments, source: Path, language: str, duration: float) -> str:
    """Build the script.md text from whisper segments."""
    lines = [
        f"# script.md (transcribed) - {source.name}",
        "",
        "> Auto-transcribed by scripts/transcribe.py (faster-whisper). This is the",
        "> planning spine for the reel-editing SOP, NOT verified copy. Skim before it becomes",
        "> on-screen captions. Timestamps are `[mm:ss]` from the start of the raw clip.",
        "",
        f"- source: `{source.as_posix()}`",
        f"- language: {language}  |  duration: {mmss(duration)}",
        "",
        "## Spoken beats",
        "",
    ]
    any_seg = False
    for seg in segments:
        text = seg.text.strip()
        if not text:
            continue
        any_seg = True
        lines.append(f"[{mmss(seg.start)}] {text}")
    if not any_seg:
        lines.append("_(no speech detected — check the audio track)_")
    lines.append("")
    return "\n".join(lines)


def main() -> "None":
    parser = argparse.ArgumentParser(
        description="Transcribe a talking-head into a timestamped script.md spine.",
    )
    parser.add_argument("video", help="path to the raw video (e.g. marketing/assets/_inbox/7-1-2026.MOV)")
    parser.add_argument(
        "--out", default=None,
        help="write the script.md here (also printed to stdout). Default: stdout only.",
    )
    parser.add_argument(
        "--model", default="base.en",
        help="faster-whisper model (default: base.en; use small.en for more accuracy).",
    )
    args = parser.parse_args()

    src = Path(args.video)
    if not src.is_absolute():
        src = (PROJECT_ROOT / src).resolve()
    if not src.exists():
        die(f"video not found: {src}")

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        die("faster-whisper is not installed. Run: python -m pip install faster-whisper")

    print(f"-> transcribing {src.name} with {args.model} (first run downloads the model)...",
          file=sys.stderr)
    model = WhisperModel(args.model, device="cpu", compute_type="int8")
    segments, info = model.transcribe(str(src), beam_size=5, vad_filter=True)

    # segments is a generator; materialize so we can render + report.
    segments = list(segments)
    script = render_script(segments, src, getattr(info, "language", "?"),
                           getattr(info, "duration", 0.0))

    if args.out:
        out = Path(args.out)
        if not out.is_absolute():
            out = (PROJECT_ROOT / out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(script, encoding="utf-8")
        print(f"-> wrote {out}", file=sys.stderr)

    sys.stdout.write(script)


if __name__ == "__main__":
    main()
