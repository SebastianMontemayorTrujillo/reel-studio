"""Validate editable timelines and map source seconds onto a shared frame clock."""

import json
import math
import os
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from silences import detect_silences

ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()
FPS = 30
SIZES = {"9:16": (1080, 1920), "4:5": (1080, 1350), "1:1": (1080, 1080), "16:9": (1920, 1080)}
TRANSITIONS = ("cut", "fade", "wipeleft", "slideleft")
LOOKS = ("original", "mono", "warm", "vivid")
FITS = ("cover", "blur")
CLIP = {"start", "end", "fit", "focus", "speed", "mute", "remove_silence", "look"}
GLOBAL = {"aspect", "quality", "transition", "transition_seconds", "music", "music_db",
          "captions", "range_frames"}


def fields(obj, allowed, where):
    if not isinstance(obj, dict):
        raise ValueError(f"{where} must be a JSON object")
    unknown = obj.keys() - allowed
    if unknown:
        raise ValueError(f"Unknown {where} field(s): {', '.join(sorted(unknown))}")


def number(value, key, low=0, high=math.inf):
    if type(value) not in (float, int) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{key} must be a finite number in [{low}, {high}]")
    return value


def choice(value, key, choices):
    if value not in choices:
        raise ValueError(f"{key} must be one of {', '.join(choices)}")
    return value


def source(value):
    if not isinstance(value, str) or not value:
        raise ValueError("Provide a local file path for each input")
    path = (ROOT / value).resolve()
    if not path.is_file():
        raise ValueError(f"Input not found: {path}")
    return str(path)


def load_plan(args):
    if args.plan:
        if args.videos:
            raise ValueError("Use either --plan or positional videos")
        plan = json.loads(Path(source(args.plan)).read_text(encoding="utf-8-sig"))
    else:
        plan = {"clips": [{"file": v} for v in args.videos]}
    fields(plan, GLOBAL | {"clips", "overlays"}, "plan")
    for key in GLOBAL:
        if getattr(args, key) is not None:
            plan[key] = getattr(args, key)
    plan.setdefault("quality", "final")
    plan.setdefault("aspect", "9:16")
    plan.setdefault("transition", "cut")
    plan.setdefault("transition_seconds", 0.3)
    plan.setdefault("music_db", -18)
    choice(plan["quality"], "quality", ("draft", "final"))
    choice(plan["transition"], "transition", TRANSITIONS)
    number(plan["transition_seconds"], "transition_seconds", 1 / FPS, 5)
    number(plan["music_db"], "music_db", -80, 0)
    if "range_frames" in plan:
        bounds = plan["range_frames"]
        if (not isinstance(bounds, list) or len(bounds) != 2
                or any(type(value) is not int for value in bounds) or not 0 <= bounds[0] < bounds[1]):
            raise ValueError("range_frames must be two whole frames with 0 <= start < end")
    if not isinstance(plan["aspect"], str):
        raise ValueError("aspect must be a comma-separated string")
    ratios = [choice(r.strip(), "aspect", SIZES) for r in plan["aspect"].split(",")]
    if len(set(ratios)) != len(ratios):
        raise ValueError("Duplicate aspect ratio")
    plan["aspect"] = ",".join(ratios)
    for key in ("music", "captions"):
        if key in plan:
            plan[key] = source(plan[key])
    if "captions" in plan and Path(plan["captions"]).suffix.lower() not in (".srt", ".vtt"):
        raise ValueError("Captions must be an SRT or WebVTT file timed to the finished edit")
    if not isinstance(plan.get("clips"), list) or not plan["clips"]:
        raise ValueError("Supply at least one video or a plan with clips")
    if not isinstance(plan.setdefault("overlays", []), list):
        raise ValueError("overlays must be a list")
    for clip in plan["clips"]:
        fields(clip, CLIP | {"file", "keep"}, "clip")
        for key in CLIP:
            if getattr(args, key) is not None:
                clip[key] = getattr(args, key)
        clip["file"] = source(clip.get("file"))
        choice(clip.get("fit", "cover"), "fit", FITS)
        choice(clip.get("look", "original"), "look", LOOKS)
        number(clip.get("focus", 0.5), "focus", 0, 1)
        number(clip.get("speed", 1), "speed", 0.5, 2)
        for key in ("mute", "remove_silence"):
            if type(clip.get(key, False)) is not bool:
                raise ValueError(f"{key} must be true or false")
        if "keep" in clip and clip.get("remove_silence"):
            raise ValueError("Use either keep spans or remove_silence")
    for layer in plan["overlays"]:
        fields(layer, {"file", "start", "at", "duration", "layout"}, "overlay")
        layer["file"] = source(layer.get("file"))
        choice(layer.get("layout", "fill"), "layout", ("fill", "inset"))
        number(layer.get("at"), "at")
        number(layer.get("duration"), "duration", 1 / FPS)
    return plan


def probe(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_format",
         "-show_streams", "-of", "json", str(path)],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise ValueError(f"Cannot probe {path}: {result.stderr.strip()[-500:]}")
    info = json.loads(result.stdout)
    streams = info.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    duration = float((video or {}).get("duration") or info.get("format", {}).get("duration") or 0)
    number(duration, f"duration of {path}", 0.000001)
    return video, audio, duration


def supports_sparse_seeks(video):
    # A held frame can begin before the preroll on variable or low-rate video.
    try:
        rate = Fraction(video.get("r_frame_rate"))
        count = int(video.get("nb_frames"))
        duration = Fraction(video.get("duration"))
        # FFprobe rounds stream duration to microseconds. Require the stream's
        # own count and clock, as containers may report nominal rates for VFR.
        return (rate >= 5 and rate == Fraction(video.get("avg_frame_rate"))
                and count > 0 and duration > 0 and abs(count / rate - duration) <= Fraction(1, 1_000_000))
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        return False


@dataclass
class Segment:
    start: float
    length: float
    spans: list
    frames: int
    audio: bool
    sparse: bool = True


@dataclass
class Timeline:
    segments: list
    layers: list
    frames: int
    overlap: int
    audio: bool


def keep_frames(pairs, start, end):
    """Quantize both tracks once. A video frame is exactly 1,600 stereo samples."""
    if not isinstance(pairs, list):
        raise ValueError("keep must be a list of [start, end] pairs")
    offset = round(start * FPS)

    def boundary(value):
        # A frame-aligned trim must not change which way a half-frame tie rounds.
        if start == offset / FPS:
            return round(value * FPS) - offset
        return round((value - start) * FPS)

    previous = 0
    spans = []
    for pair in pairs:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("Expected [start, end] in keep")
        left, right = (number(v, "keep boundary") for v in pair)
        if left < previous or right <= left:
            raise ValueError("keep spans must be ordered, positive and non-overlapping")
        previous = right
        first = boundary(max(left, start))
        last = boundary(min(right, end))
        if last > first:
            spans.append((first, last))
    if not spans:
        raise ValueError("No frames remain after trimming. Check the cut or silence settings")
    return spans


def prepare(plan):
    # Cache probes only within this job. Several clips can share one source.
    inspect = lru_cache(maxsize=None)(probe)
    analyze = lru_cache(maxsize=None)(detect_silences)

    def segment(item, layer=False):
        file = item["file"]
        video, audio, duration = inspect(file)
        if not video:
            raise ValueError(f"No video stream in {file}")
        start = number(item.get("start", 0), "start", 0, duration)
        end = start + item["duration"] if layer else item.get("end", duration)
        end = min(duration, number(end, "end", start, duration + 0.001))
        if item.pop("remove_silence", False):
            item["keep"] = analyze(Path(file))["keep"]
        spans = keep_frames(item.get("keep", [[start, end]]), start, end)
        frames = round(sum(b - a for a, b in spans) / item.get("speed", 1))
        if frames < 1:
            raise ValueError("Clip shorter than a frame at the selected speed")
        return Segment(start, end - start, spans, frames, bool(audio and not item.get("mute")),
                       sparse=supports_sparse_seeks(video))

    clips = [segment(item) for item in plan["clips"]]
    overlap = 0
    if plan["transition"] != "cut" and len(clips) > 1:
        overlap = round(plan["transition_seconds"] * FPS)
        for i, clip in enumerate(clips):
            edges = int(i > 0) + int(i + 1 < len(clips))
            if clip.frames <= overlap * edges:
                raise ValueError(f"Clip {i + 1} too short for the transition. Shorten the transition")
    frames = sum(c.frames for c in clips) - overlap * (len(clips) - 1)
    layers = [segment(item, True) for item in plan["overlays"]]
    for layer, item in zip(layers, plan["overlays"]):
        if round(item["at"] * FPS) + layer.frames > frames:
            raise ValueError("Overlay extends beyond the edited timeline")
    if "music" in plan and not inspect(plan["music"])[1]:
        raise ValueError("Music file has no audio")
    return Timeline(clips, layers, frames, overlap, any(c.audio for c in clips))


def dimensions(aspect, quality):
    w, h = SIZES[aspect]
    if quality == "draft":
        return (432, 540) if aspect == "4:5" else (w // 2, h // 2)
    return w, h
