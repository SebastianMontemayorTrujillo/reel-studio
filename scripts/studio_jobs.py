"""Validate studio edits and run one private, cancelable render at a time."""

import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
from copy import deepcopy
from pathlib import Path

from render_plan import FITS, FPS, LOOKS, SIZES, choice

RENDER = Path(__file__).resolve().with_name("render.py")
SETTINGS = ("fit", "focus", "look", "mute", "speed")


def _fields(obj, keys, label):
    if not isinstance(obj, dict) or obj.keys() != set(keys):
        raise ValueError(f"Missing or unexpected {label} fields")


def _text(value, label, limit=256):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit or
            any(ord(c) < 32 and c != "\n" for c in value)):
        raise ValueError(f"Provide a {label} of 1 to {limit} characters")
    value.encode("utf-8")  # Reject isolated surrogates before saving or rendering.


def _number(value, label, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{label} must be between {low} and {high}")


def _span(start, end, label):
    if type(start) is not int or type(end) is not int or not 0 <= start < end < 2**53:
        raise ValueError(f"Invalid {label} frame range")


def validate_edit(edit, paths, *, assets=None):
    """Check a savable edit. Unfinished edits can have no clips or pending cue repairs."""
    _fields(edit, ("name", "aspect", "clips", "music", "musicDb", "captions", "shorts"), "edit")
    _text(edit["name"], "project name")
    choice(edit["aspect"], "aspect", tuple(SIZES))
    _number(edit["musicDb"], "Music level", -80, 0)
    for key, limit in (("clips", 256), ("captions", 10000), ("shorts", 1000)):
        if not isinstance(edit[key], list) or len(edit[key]) > limit:
            raise ValueError(f"Expected a list of up to {limit} {key}")

    def media(key):
        if not isinstance(key, str) or key not in paths:
            raise ValueError("Unknown media ID")
        return assets[key] if assets is not None else None

    if edit["music"] is not None:
        music = media(edit["music"])
        if music is not None and not music["audio"]:
            raise ValueError("Music needs an audio track")
    ids = set()
    frames = 0
    for clip in edit["clips"]:
        _fields(clip, ("id", "asset", "start", "end", *SETTINGS), "clip")
        _text(clip["id"], "clip ID")
        if clip["id"] in ids:
            raise ValueError("Duplicate clip ID")
        ids.add(clip["id"])
        _span(clip["start"], clip["end"], "clip")
        asset = media(clip["asset"])
        if asset is not None and (asset["kind"] != "video" or clip["end"] > asset["frames"]):
            raise ValueError("Clip needs a video covering the selected frames")
        choice(clip["look"], "look", LOOKS)
        choice(clip["fit"], "fit", FITS)
        _number(clip["focus"], "Focus", 0, 1)
        _number(clip["speed"], "Speed", 0.5, 2)
        if clip["speed"] not in (0.5, 0.75, 1, 1.25, 1.5, 2) or type(clip["mute"]) is not bool:
            raise ValueError("Invalid speed or mute setting")
        length = round((clip["end"] - clip["start"]) / clip["speed"])
        if not length:
            raise ValueError("Clip shorter than a frame at this speed")
        frames += length

    for cue in edit["captions"]:
        _fields(cue, ("start", "end", "text"), "caption")
        _span(cue["start"], cue["end"], "caption")
        _text(cue["text"], "caption", 2000)
        for line in cue["text"].split("\n"):
            # FFmpeg recognizes new SRT timings even without a cue separator.
            if not line.strip() or re.match(r"\s*[-+]?\d+:\d+:\d+.*-->", line):
                raise ValueError("Remove blank lines or embedded timings from the caption")
    for short in edit["shorts"]:
        _fields(short, ("start", "end", "name", "stale"), "short")
        _text(short["name"], "short name")
        _span(short["start"], short["end"], "short")
        if type(short["stale"]) is not bool or (not short["stale"] and short["end"] > frames):
            raise ValueError("Review short outside the timeline")
    return frames


def _timestamp(frame):
    # FFmpeg truncates floating-point PTS for libass. Even an exact millisecond
    # can land just below the boundary, so use the last whole ms before the frame.
    seconds, ms = divmod(max(0, (frame * 1000 - 1) // FPS), 1000)
    hours, minutes = divmod(seconds // 60, 60)
    return f"{hours:02}:{minutes:02}:{seconds % 60:02},{ms:03}"


def _snapshot(body, paths, assets, folder):
    _fields(body, ("edit", "quality", "aspects", "range"), "render request")
    edit, ratios, bounds = body["edit"], body["aspects"], body["range"]
    frames = validate_edit(edit, paths, assets=assets)
    if not frames:
        raise ValueError("Add a clip before exporting")
    if any(c["end"] > frames for c in edit["captions"]):
        raise ValueError("Caption extends beyond the end of the edit")
    choice(body["quality"], "quality", ("draft", "final"))
    if (not isinstance(ratios, list) or not ratios or
            any(r not in tuple(SIZES) for r in ratios) or len(set(ratios)) != len(ratios)):
        raise ValueError("Choose one or more distinct export formats")
    plan = dict(quality=body["quality"], aspect=",".join(ratios), clips=[])
    if bounds is not None:
        if not isinstance(bounds, list) or len(bounds) != 2:
            raise ValueError("Expected a pair of frames")
        _span(*bounds, "export")
        if bounds[1] > frames:
            raise ValueError("Export range extends beyond the edit")
        matching = [s for s in edit["shorts"] if [s["start"], s["end"]] == bounds]
        if matching and all(s["stale"] for s in matching):
            raise ValueError("Review this short after changing the timeline")
        plan["range_frames"] = bounds

    def source(key):
        path = paths[key]
        if not path.is_file() or path.resolve() != path:
            raise ValueError("Source missing or moved. Check the original media and retry.")
        return str(path)

    for clip in edit["clips"]:
        key = clip["asset"]
        end = clip["end"] / FPS
        # A fractional-rate source can end just shy of its rounded frame count.
        if assets is not None:
            end = min(end, assets[key].get("duration", end))
        plan["clips"].append(dict(file=source(key), start=clip["start"] / FPS, end=end,
                                  **{k: clip[k] for k in SETTINGS}))
    if edit["music"] is not None:
        plan.update(music=source(edit["music"]), music_db=edit["musicDb"])
    files = ["cut.mp4"] if len(ratios) == 1 else [f"cut-{r.replace(':', 'x')}.mp4" for r in ratios]
    files.append("plan.json")
    cues = sorted(edit["captions"], key=lambda c: c["start"])
    srt = "".join(f"{n}\n{_timestamp(c['start'])} --> {_timestamp(c['end'])}\n{c['text']}\n\n"
                  for n, c in enumerate(cues, 1))
    if srt:
        files.append("captions.srt")
        plan["captions"] = str(folder / "captions.srt")
    return plan, srt, files


def _failure(message):
    # Renderer diagnostics may contain absolute paths. Return only known remedies.
    for needle, advice in (
        ("no space", "Free up disk space and retry the export."),
        ("input changed", "Source changed during export. Check the original and retry."),
        ("not found", "Check that your source files and FFmpeg are still available."),
        ("subtitles", "Check the captions and use FFmpeg with libass support."),
        ("encoder", "Use FFmpeg with libx264 and AAC encoding support."),
        ("probe", "Check the source media and your ffprobe installation."),
        ("required on path", "Install FFmpeg and ffprobe and add them to PATH."),
    ):
        if needle in message.lower():
            return advice
    return "Export failed. Check the source media, edit timing and FFmpeg installation."


def _stop(process):
    """Interrupt FFmpeg or ffprobe and give the renderer time to reap its child."""
    if process.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGINT)
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
        else:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           capture_output=True, timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        process.kill()


class Jobs:
    def __init__(self, root: Path):
        self.root = root.resolve() / "exports"
        self.lock = threading.Lock()
        self.states = {}
        self.active = None
        self.closed = False

    def start(self, body, paths, *, assets=None):
        with self.lock:
            if self.closed or self.active:
                raise RuntimeError("Export unavailable. Wait for the current render to finish.")
            job = secrets.token_hex(12)
            folder = self.root / job
            plan, srt, files = _snapshot(body, paths, assets, folder)
            if self.root.is_symlink():
                raise ValueError("The project exports directory cannot be a symbolic link")
            folder.mkdir(parents=True, mode=0o700)
            try:
                if srt:
                    (folder / "captions.srt").write_text(srt, encoding="utf-8")
                path = folder / "plan.json"
                path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
                process = subprocess.Popen(
                    [sys.executable, RENDER, "--plan", path, "-o", folder / "cut.mp4"],
                    env=dict(os.environ, REEL_STUDIO_PROGRESS="1"),
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    encoding="utf-8", errors="replace", start_new_session=os.name == "posix")
            except OSError:
                shutil.rmtree(folder, ignore_errors=True)
                raise
            state = dict(id=job, status="running", progress=0, files=[], error=None)
            self.states[job] = state
            worker = threading.Thread(target=self._watch, args=(state, process, folder, files))
            self.active = (job, process, worker)
            worker.start()
            return {"id": job}

    def _watch(self, state, process, folder, files):
        total = 0
        log = ""
        with process:
            for line in process.stdout:
                key, _, value = line.strip().partition("=")
                value = value.strip()
                if key in ("frame", "total_frames") and value.isdecimal() and len(value) < 20:
                    if key == "total_frames":
                        total = int(value)
                    elif total:
                        with self.lock:
                            state["progress"] = min(int(value) / total, 0.99)
                else:
                    log = (log + line)[-4096:]
        with self.lock:
            if state["status"] != "canceled":
                if process.returncode or not all((folder / name).is_file() for name in files):
                    state.update(status="failed", error=_failure(log))
                else:
                    state.update(status="done", progress=1, files=[
                        dict(name=name, url=f"exports/{folder.name}/{name}") for name in files])
            if state["status"] != "done":
                shutil.rmtree(folder, ignore_errors=True)
            self.active = None

    def status(self, job_id):
        with self.lock:
            return deepcopy(self.states[job_id])

    def file(self, job_id, name):
        state = self.status(job_id)
        if state["status"] != "done" or not any(f["name"] == name for f in state["files"]):
            raise KeyError(name)
        path = self.root / job_id / name
        if not path.is_file() or path.resolve() != path:
            raise KeyError(name)
        return path

    def cancel(self, job_id):
        with self.lock:
            state = self.states[job_id]
            if not self.active or self.active[0] != job_id:
                return deepcopy(state)
            _, process, worker = self.active
            state["status"] = "canceled"
            _stop(process)
        worker.join()
        return self.status(job_id)

    def close(self):
        with self.lock:
            self.closed = True
            active = self.active
        if active:
            self.cancel(active[0])
