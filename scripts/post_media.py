"""Download each winning post's media and extract what the agent needs to break it down.

Step 3-prep of the `viral-research` skill (the video's `reel-breakdown.sh` + `carousel-images.sh`
in one). Reads picks.json from rank_outliers.py and, per pick, builds a folder the reel-producer
agent can then READ and judge:

  reel     -> video.mp4  + frame_00..NN.jpg (evenly-spaced keyframes, plus an opening/hook frame)
  carousel -> slide_00..NN.jpg
  image    -> image.jpg
  (all)    -> meta.json   (rank, handle, url, type, breakout, likes, caption, hook candidate)

After this, run transcribe.py on each reel's video.mp4 for the spoken transcript. Then the agent
reads frames + transcript + caption and writes the hook / format / why-it-worked breakdown.

Media URLs come straight from the Apify dataset (pre-signed IG CDN links), so no login needed --
but they EXPIRE within hours, so run this right after scraping. If a direct link is dead, it falls
back to yt-dlp on the post URL.

Prereqs: ffmpeg + ffprobe on PATH; yt-dlp for the fallback (all must be on your PATH).

Usage (run from your project root):
  python scripts/post_media.py marketing/research/_runs/<date>-<niche>/picks.json
  python scripts/post_media.py <picks.json> --frames 8
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

# Output/anchor root: $REEL_STUDIO_ROOT if set, else the current working directory (your project).
PROJECT_ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"


def die(msg: str, code: int = 1) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def fetch(url: str, dest: Path) -> bool:
    """Download url -> dest. Returns True on success, False (not fatal) on failure."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=90) as resp, open(dest, "wb") as f:
            shutil.copyfileobj(resp, f)
        return dest.exists() and dest.stat().st_size > 0
    except Exception as e:  # noqa: BLE001 -- a dead CDN link shouldn't crash the whole run
        print(f"#   fetch failed ({e}) for {url[:80]}", file=sys.stderr)
        return False


def ytdlp_fallback(post_url: str, dest: Path) -> bool:
    if not shutil.which("yt-dlp"):
        return False
    print(f"#   direct link dead, trying yt-dlp on {post_url}", file=sys.stderr)
    r = subprocess.run(
        ["yt-dlp", "--no-warnings", "--no-playlist", "-f", "mp4/best",
         "-o", str(dest), post_url],
        capture_output=True, text=True,
    )
    return r.returncode == 0 and dest.exists()


def duration_s(path: Path) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True,
        )
        return float(out.stdout.strip())
    except Exception:
        return 0.0


def extract_frames(video: Path, out_dir: Path, n: int) -> int:
    """Grab an opening/hook frame + (n-1) evenly-spaced frames across the clip."""
    dur = duration_s(video)
    stamps = [0.5]
    if dur > 1:
        step = dur / n
        stamps += [round(step * (i + 0.5), 2) for i in range(1, n)]
    count = 0
    for i, ts in enumerate(stamps):
        dest = out_dir / f"frame_{i:02d}.jpg"
        r = subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostats", "-loglevel", "error",
             "-ss", str(ts), "-i", str(video), "-frames:v", "1", "-q:v", "3", str(dest)],
            capture_output=True,
        )
        if r.returncode == 0 and dest.exists():
            count += 1
    return count


def process_reel(pk: dict, folder: Path, frames: int) -> dict:
    video = folder / "video.mp4"
    ok = (pk.get("videoUrl") and fetch(pk["videoUrl"], video)) or ytdlp_fallback(pk.get("url", ""), video)
    result = {"video": None, "frames": 0}
    if ok:
        result["video"] = str(video)
        result["frames"] = extract_frames(video, folder, frames)
    else:
        print(f"#   could not get video for #{pk['rank']} @{pk['ownerUsername']}", file=sys.stderr)
    return result


def process_carousel(pk: dict, folder: Path) -> dict:
    urls = pk.get("images") or ([pk["displayUrl"]] if pk.get("displayUrl") else [])
    saved = 0
    for i, u in enumerate(urls):
        if fetch(u, folder / f"slide_{i:02d}.jpg"):
            saved += 1
    return {"slides": saved}


def process_image(pk: dict, folder: Path) -> dict:
    ok = pk.get("displayUrl") and fetch(pk["displayUrl"], folder / "image.jpg")
    return {"image": bool(ok)}


def main() -> "None":
    parser = argparse.ArgumentParser(description="Download + frame-extract each winning post.")
    parser.add_argument("picks", help="path to picks.json from rank_outliers.py")
    parser.add_argument("--frames", type=int, default=8, help="keyframes per reel (default 8)")
    args = parser.parse_args()

    picks_path = Path(args.picks)
    if not picks_path.is_absolute():
        picks_path = (PROJECT_ROOT / picks_path).resolve()
    if not picks_path.exists():
        die(f"picks not found: {picks_path}. Run rank_outliers.py first.")
    man_path = picks_path.parent / "breakdown_manifest.json"
    if man_path.exists() and man_path.samefile(picks_path):
        die("choose a picks file separate from the breakdown manifest")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        die("ffmpeg/ffprobe not on PATH.")
    picks = json.loads(picks_path.read_text(encoding="utf-8"))

    base = picks_path.parent / "picks"
    base.mkdir(parents=True, exist_ok=True)
    manifest = []
    for pk in picks:
        folder = base / f"{pk['rank']:02d}-{pk['ownerUsername']}"
        folder.mkdir(parents=True, exist_ok=True)
        print(f"# #{pk['rank']} @{pk['ownerUsername']} ({pk['type']}, {pk['breakout']}x)", file=sys.stderr)
        if pk["type"] == "reel":
            media = process_reel(pk, folder, args.frames)
        elif pk["type"] == "carousel":
            media = process_carousel(pk, folder)
        else:
            media = process_image(pk, folder)

        caption = pk.get("caption") or ""
        meta = {
            "rank": pk["rank"], "handle": pk["ownerUsername"], "url": pk.get("url"),
            "type": pk["type"], "breakout": pk["breakout"], "likes": pk.get("likesCount"),
            "comments": pk.get("commentsCount"), "timestamp": pk.get("timestamp"),
            "caption": caption,
            "hook_candidate": caption.splitlines()[0].strip() if caption.strip() else "",
            "media": media, "folder": str(folder),
        }
        (folder / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        manifest.append(meta)

    man_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    reels = [m for m in manifest if m["type"] == "reel" and m["media"].get("video")]
    print(f"# {len(manifest)} picks prepped -> {base}", file=sys.stderr)
    print(f"# next: transcribe the {len(reels)} reel(s), then read frames+transcript per pick.",
          file=sys.stderr)
    print(str(man_path))  # stdout = manifest path


if __name__ == "__main__":
    main()
