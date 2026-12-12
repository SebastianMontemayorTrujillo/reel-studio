"""Local JPEG sampler shared by thumbnail selection and keyless render review."""

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def add_frame_options(parser):
    def edge(value):
        size = int(value)
        if not 16 <= size <= 16384:
            raise argparse.ArgumentTypeError("max-edge must be 16 to 16384 pixels")
        return size

    parser.add_argument("--max-edge", type=edge, help="limit the longer edge in pixels (default: full size)")
    parser.add_argument("--cache-dir", type=Path, help="reuse verified JPEGs in this local folder")


def run(command):
    result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise ValueError(result.stderr.strip()[-1000:] or f"{command[0]} failed")
    return result.stdout


def video_info(video):
    raw = run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "V:0", "-show_entries",
               "stream=duration,nb_frames:format=duration", "-of", "json", str(video)])
    probe = json.loads(raw)
    if not probe.get("streams"):
        raise ValueError("No video stream found")
    stream = probe["streams"][0]
    frames = int(stream.get("nb_frames", 0))
    for source in (stream, probe.get("format", {})):
        seconds = float(source.get("duration", 0))
        if math.isfinite(seconds) and seconds > 0:
            return seconds, frames
    raise ValueError(f"Cannot determine video duration for {video.name}")


def extract(video, folder, count, max_edge):
    """Sample on real presentation timestamps, including variable-rate phone footage."""
    def decode(select, seek=None, limit=None):
        command = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-copyts", "-start_at_zero"]
        if seek is not None:
            command += ["-ss", f"{seek:.6f}"]
        command += ["-protocol_whitelist", "file", "-i", str(video), "-map", "0:V:0"]
        filters = [f"select='{select}'"]
        if max_edge:
            filters.append(f"scale='min(iw,{max_edge})':'min(ih,{max_edge})':force_original_aspect_ratio=decrease")
        # Preserve the actual source timestamp in each filename. Floor to milliseconds
        # so seeking back to that instant doesn't advance into the NEXT video frame.
        filters.extend(["settb=1/1000000", "setpts=floor(T*1000+0.00001)*1000"])
        if limit:
            command += ["-frames:v", str(limit)]
        run(command + ["-vf", ",".join(filters), "-fps_mode", "passthrough",
                       "-enc_time_base", "1:1000", "-frame_pts", "1", "-q:v",
                       "2" if count else "3", str(folder / "%09d.jpg")])

    if count is None:
        # Select the first actual frame of each quarter-second, then each second.
        decode("isnan(prev_selected_t)+if(lt(t,8),gt(floor(4*t),floor(4*prev_selected_t)),"
               "gt(floor(t),floor(prev_selected_t)))")
    else:
        seconds, available = video_info(video)
        step = seconds * .84 / (count - 1) if count > 1 else 0
        first = seconds * (.08 if count > 1 else .5)
        if available and (available < 13 or count > available * .84):
            # The 8% margins can consume the only available frame or put the
            # final seek past EOF. Spread dense requests over actual frame numbers.
            target = f"selected_n*{available-1}/{count-1}" if count > 1 else str(available // 2)
            decode(f"gte(n,{target})", limit=count)
        elif not available and seconds <= 1:
            decode(f"gte(t+0.000001,selected_n*{step:.8f})", limit=count)
        elif step > 5 or (count == 1 and seconds > 5):
            # Far-apart stills can skip whole GOPs instead of decoding a long recording.
            for i in range(count):
                decode("1", seek=first + step * i, limit=1)
        else:
            decode(f"gte(t+0.000001,{first:.8f}+selected_n*{step:.8f})", limit=count)
    images = sorted(folder.glob("*.jpg"), key=lambda p: int(p.stem))
    if not images or any(not p.stat().st_size for p in images):
        raise ValueError(f"No frames extracted from {video.name}")
    return images


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def cache_key(source_hash, count, max_edge):
    # Include the algorithm and local tool identities so upgrades invalidate old JPEGs.
    h = hashlib.sha256(Path(__file__).read_bytes())
    h.update(f"{source_hash}:{count}:{max_edge}".encode())
    for name in (("ffmpeg", "ffprobe") if count else ("ffmpeg",)):
        binary = shutil.which(name)
        if not binary:
            raise ValueError(f"{name} is required on PATH")
        stat = Path(binary).stat()
        h.update(f"{binary}:{stat.st_size}:{stat.st_mtime_ns}".encode())
    return h.hexdigest()


def verified_images(index, key):
    data = json.loads(index.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("key") != key:
        raise ValueError
    records = data.get("images")
    if not isinstance(records, dict) or not records or len(records) != data.get("count"):
        raise ValueError
    images = []
    for name, digest in sorted(records.items()):
        path = index.parent / name
        if (not name.endswith(".jpg") or not name[:-4].isdigit()
                or path.is_symlink() or not path.is_file() or checksum(path) != digest):
            raise ValueError
        images.append(path)
    return images


def cached_images(video, cache_dir, count, max_edge):
    source_hash = checksum(video)
    key = cache_key(source_hash, count, max_edge)
    folder = cache_dir.resolve() / f"frames-{key}"
    folder.mkdir(parents=True, exist_ok=True)
    if folder.is_symlink():
        raise ValueError("Refusing a linked frame cache entry")
    index = folder / "index.json"
    try:
        images = verified_images(index, key)
    except (OSError, ValueError):
        # Only publish the index once all images have been written successfully.
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            staged = extract(video, Path(tmp), count, max_edge)
            if checksum(video) != source_hash:
                raise ValueError("Source changed during extraction. Please retry.")
            records = {p.name: checksum(p) for p in staged}
            images = [p.replace(folder / p.name) for p in staged]
            manifest = Path(tmp) / "index.json"
            data = {"key": key, "count": len(records), "images": records}
            manifest.write_text(json.dumps(data), encoding="utf-8")
            manifest.replace(index)
    else:
        print(f"# frame cache hit ({len(images)} JPEGs)", file=sys.stderr)
    return images


def sample_frames(video, work, *, count=None, max_edge=None, cache_dir=None):
    """Return (seconds, JPEG) pairs in a fresh work folder or an opt-in cache."""
    if cache_dir:
        images = cached_images(video, cache_dir, count, max_edge)
    else:
        images = extract(video, work, count, max_edge)
    return [(int(p.stem) / 1000, p) for p in images]
