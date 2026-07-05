"""Fetch media from a URL into the marketing/ asset tree with correct format + naming.

The reel-producer agent's download hands. Paste a link and pick a kind; this pulls the
media with yt-dlp, converts it to the right format, and files it in the right folder
with a dated, convention-matching filename. Works on any yt-dlp-supported site
(YouTube, TikTok, Instagram Reels, X, etc.).

kinds:
  music     -> MP3 (best audio)          -> marketing/assets/music/  (tagged `ref`)
  video     -> MP4 (best <=1080p)        -> marketing/assets/_inbox/  (unfiled; you move it)
  reference -> MP4 (best <=1080p) + .info -> marketing/assets/reference-clips/ (competitor study)

Filenames follow the asset-tree naming convention: YYYY-MM-DD_<type>_<subject>.ext
Subject comes from --subject or is derived from the media title.

Prereqs: yt-dlp and ffmpeg must be on your PATH.

Usage (run from your project root):
  python scripts/ytdl.py music "<url>"
  python scripts/ytdl.py video "<url>" --subject "campus-golden-hour"
  python scripts/ytdl.py reference "<tiktok-or-ig-url>"

Note on music: audio pulled from YouTube is a copyright gray area. Downloads are tagged
`ref` (reference/scratch track) and are NOT cleared for publishing. Clear a license before
any track goes into a published Reel.
"""

import argparse
import datetime as _dt
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

# Output/anchor root: $REEL_STUDIO_ROOT if set, else the current working directory (your project).
PROJECT_ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()
ASSETS = PROJECT_ROOT / "marketing" / "assets"

# kind -> (type-tag for the filename, destination folder)
KINDS = {
    "music": ("music_ref", ASSETS / "music"),
    "video": ("dl", ASSETS / "_inbox"),
    "reference": ("ref", ASSETS / "reference-clips"),
}


def die(msg: str, code: int = 1) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def slugify(text: str) -> str:
    """lowercase, hyphen-separated, ascii-ish, trimmed to a sane length."""
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text[:60] or "untitled"


def platform_slug(url: str) -> str:
    """Short host tag for reference filenames, e.g. tiktok / instagram / youtube."""
    host = (urlparse(url).hostname or "").lower().lstrip("www.")
    for name in ("tiktok", "instagram", "youtube", "youtu", "twitter", "x.com", "facebook"):
        if name in host:
            return "youtube" if name == "youtu" else name.replace(".com", "")
    return slugify(host.split(".")[0]) if host else "web"


def get_title(url: str) -> str:
    """Ask yt-dlp for the media title without downloading; empty string on failure."""
    try:
        out = subprocess.run(
            ["yt-dlp", "--no-warnings", "--skip-download", "--print", "title", url],
            capture_output=True, text=True, timeout=60,
        )
        if out.returncode == 0:
            return out.stdout.strip().splitlines()[0] if out.stdout.strip() else ""
    except Exception:
        pass
    return ""


def build_yt_dlp_cmd(kind: str, url: str, out_template: str) -> list:
    common = ["yt-dlp", "--no-playlist", "--no-warnings", "-o", out_template]
    if kind == "music":
        return common + ["-x", "--audio-format", "mp3", "--audio-quality", "0", url]
    # video + reference: best mp4 up to 1080p, merged to mp4
    fmt = "bv*[height<=1080]+ba/b[height<=1080]/b"
    cmd = common + ["-f", fmt, "--merge-output-format", "mp4"]
    if kind == "reference":
        cmd += ["--write-info-json"]
    return cmd + [url]


def main() -> "None":
    parser = argparse.ArgumentParser(
        description="Download media into the marketing/ asset tree.",
    )
    parser.add_argument("kind", choices=sorted(KINDS), help="what the download is for")
    parser.add_argument("url", help="the link to download")
    parser.add_argument(
        "--subject", default=None,
        help="short subject for the filename (default: derived from the media title)",
    )
    args = parser.parse_args()

    if not shutil.which("yt-dlp"):
        die("yt-dlp is not on PATH. Install it (pip install yt-dlp) and retry.")
    if not shutil.which("ffmpeg"):
        print("warning: ffmpeg not found on PATH; audio extraction / mp4 merge may fail.",
              file=sys.stderr)

    type_tag, dest = KINDS[args.kind]
    dest.mkdir(parents=True, exist_ok=True)

    # Subject slug: explicit flag wins, else derive from the media title.
    if args.subject:
        subject = slugify(args.subject)
    else:
        title = get_title(args.url)
        subject = slugify(title) if title else "untitled"

    date = _dt.date.today().isoformat()  # YYYY-MM-DD at run time
    if args.kind == "reference":
        stem = f"{date}_{type_tag}_{platform_slug(args.url)}_{subject}"
    else:
        stem = f"{date}_{type_tag}_{subject}"

    ext = "mp3" if args.kind == "music" else "mp4"
    # yt-dlp fills %(ext)s; we pin the stem so naming is deterministic.
    out_template = str(dest / f"{stem}.%(ext)s")

    cmd = build_yt_dlp_cmd(args.kind, args.url, out_template)
    print(f"-> downloading ({args.kind}) into {dest}", file=sys.stderr)
    result = subprocess.run(cmd)
    if result.returncode != 0:
        die(f"yt-dlp exited with code {result.returncode}", result.returncode)

    final = dest / f"{stem}.{ext}"
    if not final.exists():
        # Fall back to whatever matching file yt-dlp produced (extension can vary).
        matches = sorted(dest.glob(f"{stem}.*"))
        matches = [m for m in matches if m.suffix != ".json"]
        if matches:
            final = matches[0]
        else:
            die("download reported success but no output file was found.")

    print(str(final.resolve()))
    if args.kind == "music":
        print("note: reference/scratch track, NOT cleared for publishing. Clear a license "
              "before using in a published Reel.", file=sys.stderr)


if __name__ == "__main__":
    main()
