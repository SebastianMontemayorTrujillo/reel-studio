"""Transcribe a raw talking-head into a script.md-shaped spine for the reel pipeline.

The reel-producer agent's transcription hands. When a take is UNSCRIPTED, the reel-editing
MVES SOP still needs the spoken words as text up front to plan the edit: caption chunks,
b-roll beats, the first-5s hyper-cut. This runs faster-whisper locally over the video and
emits an ordered, timestamped script the agent can slot b-roll and captions against.

Add --srt or --vtt for word-timed captions on the same timeline. Transcribe the final cut
for subtitles if you have removed or rearranged any footage since the planning pass.

Output shape (a `script.md`): one line per spoken segment, each tagged with a `[mm:ss]`
beat marker so build.md can reference real timestamps.

Prereqs: pip install -r scripts/requirements.txt and ffmpeg on your PATH.
The `base.en` model auto-downloads on first run and is cached.

Usage (run from your project root):
  python scripts/transcribe.py "marketing/assets/_inbox/7-1-2026.MOV"
  python scripts/transcribe.py "<video>" --out marketing/reels/2026-07-01-slug/script.md
  python scripts/transcribe.py "<video>" --model small.en
  python scripts/transcribe.py "<cut.mp4>" --language es --srt cut.srt --vtt cut.vtt
  python scripts/transcribe.py "<video>" --fast --cache-dir .reel-cache

Note: whisper accuracy on fast/unscripted/noisy speech isn't perfect. Skim the transcript
before it becomes on-screen captions.
"""

import argparse
import hashlib
import html
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from importlib import metadata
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


@dataclass
class Segment:
    start: float
    end: float
    text: str
    words: list  # [start seconds, end seconds, text] per Whisper word


def transcribe(src, model_name, options):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        die('faster-whisper is not installed. Run: python -m pip install faster-whisper "av<19"')

    print(f"-> transcribing {src.name} with {model_name} (first run downloads the model)...",
          file=sys.stderr)
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    try:
        segments, info = model.transcribe(str(src), **options)
    except TypeError as exc:
        if "unexpected keyword argument 'metadata_errors'" not in str(exc):
            raise
        die('This faster-whisper version needs an older PyAV. Run: python -m pip install "av<19"')
    return {
        "language": info.language,
        "duration": info.duration,
        "segments": [
            {"start": seg.start, "end": seg.end, "text": seg.text,
             "words": [[w.start, w.end, w.word] for w in (getattr(seg, "words", None) or [])]}
            for seg in segments
        ],
    }


def atomic_write(path, text):
    """Don't leave a partial transcript or truncate a hardlinked source."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with temp:
            temp.write(text)
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def cached_transcript(src, model, options, directory):
    # A local model directory can change in place independently of its name.
    if Path(model).is_dir():
        print("-> skipping transcript cache for a local model directory", file=sys.stderr)
        return transcribe(src, model, options)

    try:
        version = metadata.version("faster-whisper")
    except metadata.PackageNotFoundError:
        version = "unknown"
    stat = src.stat()

    def verify_input():
        now = src.stat()
        if (now.st_ino, now.st_mtime_ns, now.st_size) != (stat.st_ino, stat.st_mtime_ns, stat.st_size):
            die("video changed during transcription, retry once it has finished writing")

    key = hashlib.sha256(json.dumps([1, version, model, options], sort_keys=True).encode())
    with src.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            key.update(chunk)
    path = directory / f"transcript-{key.hexdigest()}.json"
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
        data = entry["transcript"]
        if entry["key"] == key.hexdigest() and entry["sha256"] == checksum(data):
            verify_input()
            print("-> reusing cached transcript", file=sys.stderr)
            return data
    except (FileNotFoundError, ValueError, TypeError, KeyError):
        pass

    data = transcribe(src, model, options)
    verify_input()
    atomic_write(path, json.dumps({"key": key.hexdigest(), "sha256": checksum(data),
                                   "transcript": data}, ensure_ascii=False))
    return data


def checksum(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def caption_groups(segments, limit):
    """Keep pauses out of cues and preserve speech order across Whisper segments."""
    previous_end = 0
    for seg in segments:
        text = seg.text.split()
        if not text:
            continue
        words = seg.words
        # Preserve the entire segment even if Whisper omitted a word during alignment.
        tokens = "".join(w for _, _, w in words)
        if ("".join(tokens.split()) != "".join(text)
                or any(start is None or end is None for start, end, _ in words)):
            # Approximate only within this segment. Never run a cue over the next pause.
            print(f"warning: estimating word timing at {mmss(seg.start)}", file=sys.stderr)
            step = (seg.end - seg.start) / len(text)
            words = [(seg.start + i * step, seg.start + (i + 1) * step, " " + word)
                     for i, word in enumerate(text)]

        group = []
        for i, (start, end, word) in enumerate(words):
            if not group:
                cue_start = max(previous_end, round(start * 1000))
            group.append(" " + text[i] if len(words) == len(text) else word)
            last = i + 1 == len(words)
            if last or len(group) >= limit or words[i + 1][0] - end >= 0.45:
                # Whisper tokens contain leading spaces where appropriate.
                label = " ".join("".join(group).split())
                if label:
                    previous_end = max(cue_start + 1, round(end * 1000))
                    yield cue_start, previous_end, label
                group.clear()


def stamp(ms, separator):
    seconds, millis = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}{separator}{millis:03d}"


def subtitles(cues, vtt=False):
    sep = "." if vtt else ","
    lines = ["WEBVTT", ""] if vtt else []
    for index, (start, end, text) in enumerate(cues, 1):
        if not vtt:
            lines.append(str(index))
        lines.append(f"{stamp(start, sep)} --> {stamp(end, sep)}")
        lines.append(html.escape(text, quote=False) if vtt else text)
        lines.append("")
    return "\n".join(lines) + "\n" if lines else ""


def main():
    parser = argparse.ArgumentParser(
        description="Transcribe a talking-head into a timestamped script.md spine and captions.",
    )
    parser.add_argument("video", help="path to the raw video or final cut")
    parser.add_argument("--out", help="also write script.md here (default: stdout only)")
    parser.add_argument("--srt", help="write source-timed SubRip subtitles here")
    parser.add_argument("--vtt", help="write source-timed WebVTT subtitles here")
    parser.add_argument("--words-per-cue", type=int, choices=range(1, 7), default=3,
                        help="maximum words per caption (default: 3)")
    parser.add_argument("--model", help="faster-whisper model (default: base.en for English, "
                        "base for other languages or auto)")
    parser.add_argument("--language", type=str.lower, help="language code (en, es, ...) or auto")
    parser.add_argument("--fast", action="store_true", help="greedy decoding without retries "
                        "(faster, potentially less accurate than the default beam size of 5)")
    parser.add_argument("--cache-dir", help="save transcripts with word times locally and reuse "
                        "them for identical input bytes and recognition settings")
    args = parser.parse_args()

    src = (PROJECT_ROOT / args.video).resolve()
    if not src.is_file():
        die(f"video not found: {src}")
    outputs = {kind: (PROJECT_ROOT / value).resolve()
               for kind, value in [("md", args.out), ("srt", args.srt), ("vtt", args.vtt)] if value}
    protected = [src]
    for path in outputs.values():
        if path in protected or (path.exists() and any(p.exists() and path.samefile(p) for p in protected)):
            die("input and output paths must be distinct")
        protected.append(path)

    english = args.language in (None, "en")
    model = args.model or ("base.en" if english else "base")
    if not english and model.endswith(".en"):
        die(f"{model} is English-only, use a multilingual model such as --model base")
    options = {"beam_size": 5, "vad_filter": True,
               "word_timestamps": bool(args.srt or args.vtt or args.cache_dir)}
    if args.language not in (None, "auto"):
        options["language"] = args.language
    if args.fast:
        options.update(beam_size=1, best_of=1, temperature=0.0)

    try:
        if args.cache_dir:
            data = cached_transcript(src, model, options, PROJECT_ROOT / args.cache_dir)
        else:
            data = transcribe(src, model, options)
        segments = [Segment(**seg) for seg in data["segments"]]
        script = render_script(segments, src, data["language"], data["duration"])
        if args.srt or args.vtt:
            cues = list(caption_groups(segments, args.words_per_cue))
        for kind, path in outputs.items():
            atomic_write(path, script if kind == "md" else subtitles(cues, vtt=kind == "vtt"))
            print(f"-> wrote {path}", file=sys.stderr)
    except (OSError, ValueError, RuntimeError) as exc:
        die(str(exc))
    sys.stdout.write(script)


if __name__ == "__main__":
    main()
