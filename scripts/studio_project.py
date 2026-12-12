"""Private, single-writer edit state and read-only source previews."""

import json
import math
import os
import secrets
import subprocess
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from render_plan import FPS
from studio_jobs import validate_edit

STATIC = Path(__file__).resolve().with_name("studio")
# Restrict uploads to self-contained media. Playlists could open other local files.
INPUT = ["-protocol_whitelist", "file", "-format_whitelist",
         "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpeg,mpegts,ogg,mp3,wav,flac,aac"]
TYPES = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
    ".mkv": "video/x-matroska", ".webm": "video/webm", ".avi": "video/x-msvideo",
    ".mpg": "video/mpeg", ".mpeg": "video/mpeg", ".ts": "video/mp2t",
    ".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav",
    ".flac": "audio/flac", ".aac": "audio/aac", ".ogg": "audio/ogg", ".opus": "audio/ogg",
}


def run(command, timeout=30):
    try:
        return subprocess.run(command, check=True, timeout=timeout, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL).stdout
    except subprocess.TimeoutExpired:
        raise ValueError("Reading this media timed out") from None
    except subprocess.CalledProcessError:
        raise ValueError("Unreadable media. Check the file and its codecs") from None


def describe(path, name, key):
    if not path.is_file():
        raise ValueError(f"Missing source: {name}")
    result = run(["ffprobe", "-v", "error", *INPUT, "-show_entries",
                  "stream=codec_type,duration,width,height:stream_disposition=attached_pic:format=duration",
                  "-of", "json", str(path)])
    info = json.loads(result)
    streams = info.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), {})
    audio = next((s for s in streams if s["codec_type"] == "audio"), {})
    duration = float((video or audio).get("duration") or info.get("format", {}).get("duration") or 0)
    if not (video or audio) or not math.isfinite(duration) or round(duration * FPS) < 1:
        raise ValueError("No usable video or audio track")
    return dict(id=key, name=name, kind="video" if video else "audio", duration=duration,
                frames=round(duration * FPS), width=video.get("width", 0),
                height=video.get("height", 0), audio=bool(audio))


@lru_cache(maxsize=256)
def preview(path, kind, duration, stamp):
    """Cache by source identity. Keep PCM in FFmpeg, return at most 1024 peaks."""
    command = ["ffmpeg", "-v", "error", "-threads", "1", "-filter_threads", "1",
               *INPUT, "-i", str(path)]
    if kind == "poster":
        image = run(command + ["-map", "0:V:0", "-vf", "scale=320:180:force_original_aspect_ratio=decrease",
                               "-frames:v", "1", "-c:v", "mjpeg", "-f", "image2pipe", "-"])
        if not image:
            raise ValueError("No decodable video frame")
        return image

    samples = math.ceil(duration * 24000 / 1024)
    filters = (f"aresample=24000,asetnsamples=n={samples}:p=0,"
               "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=Peak_level,"
               "ametadata=print:key=lavfi.astats.Overall.Peak_level:file=-")
    data = run(command + ["-map", "0:a:0", "-af", filters, "-frames:a", "1024",
                          "-f", "null", "-"], timeout=180)
    levels = [10 ** (float(line.split(b"=")[1]) / 20) for line in data.splitlines()
              if line.startswith(b"lavfi.astats.Overall.Peak_level=")]
    if not levels:
        raise ValueError("No decodable audio samples")
    peak = max(levels) or 1
    return {"peaks": [round(value / peak, 4) for value in levels]}


def lock_project(handle):
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise RuntimeError("Project is already open. Use its existing studio session") from None


class Project:
    def __init__(self, root, videos):
        self.root = root.resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.file = self.root / "project.json"
        self.lock = threading.Lock()
        self.decoders = threading.BoundedSemaphore(2)
        self.handle = (self.root / "project.lock").open("a+b")
        try:
            lock_project(self.handle)
            videos = [Path(path).resolve() for path in videos]
            if self.file.is_symlink():
                raise ValueError("Expected a regular project.json")
            if self.file.exists():
                self.load()
                if videos and list(map(str, videos)) != self.state["inputs"]:
                    raise ValueError("Project already exists with different inputs. Use a new --project")
            else:
                self.create(videos)
        except BaseException:
            self.handle.close()
            raise

    def close(self):
        with self.lock:
            self.handle.close()

    def load(self):
        try:
            self.state = state = json.loads(self.file.read_text(encoding="utf-8"))
            if (not isinstance(state, dict) or type(state.get("revision")) is not int
                    or not isinstance(state.get("inputs"), list)):
                raise ValueError()
            paths, assets = self.sources()
            if assets.keys() != paths.keys() or len(assets) != len(state["assets"]):
                raise ValueError()
            validate_edit(state["edit"], paths, assets=assets)
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            raise ValueError("Invalid project.json. Restore the project or choose a new --project") from None

    def create(self, videos):
        demo = STATIC / "demo"
        paths = {}
        assets = []
        clips = []
        for path in videos or [demo / "dawn.mp4", demo / "dusk.mp4"]:
            key = secrets.token_hex(12)
            asset = describe(path, path.name, key)
            if asset["kind"] != "video":
                raise ValueError(f"Expected video: {path.name}")
            paths[key] = str(path)
            assets.append(asset)
            clips.append(dict(id=f"c{len(clips)+1}", asset=key, start=0, end=asset["frames"],
                              speed=1, mute=False, fit="cover", focus=0.5, look="original"))
        music = None
        if not videos:
            music = secrets.token_hex(12)
            path = demo / "tide.m4a"
            assets.append(describe(path, path.name, music))
            paths[music] = str(path)
        edit = dict(name=videos[0].stem if videos else "Golden hour", aspect="16:9", clips=clips,
                    music=music, musicDb=-6 if music else -18, captions=[], shorts=[])
        validate_edit(edit, paths, assets={item["id"]: item for item in assets})
        self.commit(dict(inputs=list(map(str, videos)), paths=paths, assets=assets, edit=edit, revision=1))

    def commit(self, state):
        # Publish on disk before changing what readers see.
        if self.handle.closed:
            raise RuntimeError("Project is closing")
        temp = tempfile.NamedTemporaryFile("w", dir=self.root, encoding="utf-8", delete=False)
        try:
            with temp:
                json.dump(state, temp, allow_nan=False)
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(temp.name, self.file)
            self.state = state
        finally:
            Path(temp.name).unlink(missing_ok=True)

    def snapshot(self):
        state = self.state
        return {key: state[key] for key in ("edit", "revision", "assets")}

    def path(self, key):
        return self.root / self.state["paths"][key]

    def sources(self):
        state = self.state
        paths = {key: self.root / path for key, path in state["paths"].items()}
        return paths, {asset["id"]: asset for asset in state["assets"]}

    def save(self, body):
        if set(body) != {"revision", "edit"} or type(body["revision"]) is not int:
            raise ValueError("Expected edit and integer revision")
        with self.lock:
            if body["revision"] != self.state["revision"]:
                raise RuntimeError("Newer changes saved in another tab. Reload to continue")
            paths, assets = self.sources()
            validate_edit(body["edit"], paths, assets=assets)
            revision = body["revision"] + 1
            self.commit(dict(self.state, revision=revision, edit=body["edit"]))
            return {"revision": revision}

    def upload(self, name, stream, length):
        suffix = Path(name).suffix.lower()
        if (suffix not in TYPES or len(name) > 255 or not name.isprintable()
                or "/" in name or "\\" in name):
            raise ValueError("Use a plain video or audio filename, such as clip.mp4 or track.wav")
        key = secrets.token_hex(12)
        target = self.root / "imports" / (key + suffix)
        target.parent.mkdir(exist_ok=True)
        if target.parent.is_symlink():
            raise ValueError("Expected a local imports directory")
        file = target.open("xb")
        try:
            with file:
                while length:
                    chunk = stream.read(min(length, 256 * 1024))
                    if not chunk:
                        raise ValueError("Incomplete media upload")
                    file.write(chunk)
                    length -= len(chunk)
            with self.decoders:
                asset = describe(target, name, key)
            with self.lock:
                paths = {**self.state["paths"], key: str(target.relative_to(self.root))}
                self.commit(dict(self.state, paths=paths, assets=[*self.state["assets"], asset]))
            return {"asset": asset}
        except BaseException:
            target.unlink(missing_ok=True)
            raise

    def preview(self, key, kind):
        paths, assets = self.sources()
        source, asset = paths[key], assets[key]
        if not source.is_file() or source.resolve() != source:
            raise KeyError(key)
        if (kind == "poster" and asset["kind"] != "video") or (kind == "peaks" and not asset["audio"]):
            raise KeyError(key)
        with self.decoders:
            stat = source.stat()
            stamp = (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            return preview(source, kind, asset["duration"], stamp)
