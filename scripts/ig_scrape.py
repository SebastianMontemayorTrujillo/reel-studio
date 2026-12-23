"""Scrape a niche's Instagram competitors via Apify, save the raw post dataset.

Step 1 of the viral-research skill. Given a list of Instagram handles, this runs Apify's
`apify/instagram-post-scraper` actor and writes every post it pulls (likes, comments,
timestamp, type, media URLs, caption) to a local dataset.json. `rank_outliers.py` reads
that file next to find the breakout posts.

This mirrors the reel-producer "hands" convention (ytdl.py / transcribe.py / silences.py /
review.py): a small deterministic script the reel-producer agent runs, no SaaS UI in the loop.

Apify is the ONE external/paid dependency, and it's cheap: a handful of handles x ~30 posts runs
about $0.11-0.18, inside Apify's free $5/mo credit. Scraped data is RESEARCH-ONLY (study the
patterns, never republish someone's post) -- same posture as ytdl.py's "reference/scratch" tag.

Auth: set APIFY_TOKEN in the env (Apify console -> Settings -> API & Integrations -> Personal API
token). `setx APIFY_TOKEN <token>` on Windows, then reopen the shell.

Usage (run from your project root):
  python scripts/ig_scrape.py @handle1 @handle2 @handle3
  python scripts/ig_scrape.py --handles-file marketing/research/competitor-list.md
  python scripts/ig_scrape.py @handle --limit 40 --days 21 --out path/to/dataset.json

Handles may be given as @name, plain name, or a full instagram.com/<name>/ URL.
"""

import argparse
import datetime as _dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

# Output/anchor root: $REEL_STUDIO_ROOT if set, else the current working directory (your project).
PROJECT_ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()

ACTOR = "apify~instagram-post-scraper"
# run-sync-get-dataset-items runs the actor and returns the dataset items in one call (no polling).
ENDPOINT = f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items"


def die(msg: str, code: int = 1) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def slugify(text: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", text.strip().lower())
    return re.sub(r"-{2,}", "-", text).strip("-")[:60] or "scan"


def normalize_handle(raw: str) -> str:
    """@name / name / instagram.com/name/ -> bare username."""
    raw = raw.strip().strip(",")
    if not raw:
        return ""
    m = re.search(r"instagram\.com/([^/?#]+)", raw)
    if m:
        raw = m.group(1)
    return raw.lstrip("@").strip("/")


def read_handles_file(path: Path) -> list:
    """Pull handles from a markdown list; ignore blanks, headings, and HTML/`<!-- -->` comments."""
    handles = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("<!--"):
            continue
        line = line.lstrip("-*+ ").strip()  # markdown bullet
        h = normalize_handle(line)
        if h:
            handles.append(h)
    return handles


def run_actor(token: str, handles: list, limit: int, days: int) -> list:
    payload = {
        "username": handles,
        "resultsLimit": limit,
        "onlyPostsNewerThan": f"{days} days",
        "skipPinnedPosts": True,
    }
    data = json.dumps(payload).encode("utf-8")
    # Give the sync run generous headroom; big handle lists can take a few minutes.
    url = f"{ENDPOINT}?token={token}&timeout=540"
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    print(f"# scraping {len(handles)} handle(s) x up to {limit} posts (< {days}d) via Apify...",
          file=sys.stderr)
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:500]
        if e.code in (401, 403):
            die("Apify rejected the token (401/403). Check APIFY_TOKEN.")
        die(f"Apify HTTP {e.code}: {body}")
    except urllib.error.URLError as e:
        die(f"could not reach Apify: {e.reason}")


def main() -> "None":
    parser = argparse.ArgumentParser(description="Scrape IG competitor posts via Apify.")
    parser.add_argument("handles", nargs="*", help="IG handles (@name / name / profile URL)")
    parser.add_argument("--handles-file", help="markdown/text file with one handle per line")
    parser.add_argument("--limit", type=int, default=30,
                        help="max posts to pull per handle (Apify resultsLimit; default 30)")
    parser.add_argument("--days", type=int, default=14,
                        help="only posts newer than N days (default 14)")
    parser.add_argument("--niche", default=None,
                        help="short niche label for the run folder name (e.g. ai-creators)")
    parser.add_argument("--out", default=None,
                        help="dataset.json path (default: marketing/research/_runs/<date>-<niche>/)")
    args = parser.parse_args()

    token = os.environ.get("APIFY_TOKEN")
    if not token:
        die("APIFY_TOKEN is not set. Get a Personal API token at console.apify.com "
            "(Settings -> API & Integrations), then `setx APIFY_TOKEN <token>` and reopen the shell.")

    handles = [normalize_handle(h) for h in args.handles]
    if args.handles_file:
        hf = Path(args.handles_file)
        if not hf.is_absolute():
            hf = (PROJECT_ROOT / hf).resolve()
        if not hf.exists():
            die(f"handles file not found: {hf}")
        handles += read_handles_file(hf)
    handles = list(dict.fromkeys(h for h in handles if h))  # de-dupe, keep order
    if not handles:
        die("no handles given. Pass @handles or --handles-file marketing/research/competitor-list.md")

    date = _dt.date.today().isoformat()
    niche = slugify(args.niche) if args.niche else "scan"
    if args.out:
        out_path = (PROJECT_ROOT / args.out).resolve()
    else:
        out_path = PROJECT_ROOT / "marketing" / "research" / "_runs" / f"{date}-{niche}" / "dataset.json"
    if args.handles_file and out_path.exists() and out_path.samefile(hf):
        die("choose a dataset output separate from the handles file")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    items = run_actor(token, handles, args.limit, args.days)
    out_path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")

    # Per-handle tally so you see coverage (some handles may return nothing if private/typo).
    by_handle = {}
    for it in items:
        by_handle[it.get("ownerUsername", "?")] = by_handle.get(it.get("ownerUsername", "?"), 0) + 1
    print(f"# {len(items)} posts from {len(by_handle)} handle(s) -> {out_path}", file=sys.stderr)
    for h in handles:
        print(f"#   @{h}: {by_handle.get(h, 0)} posts", file=sys.stderr)
    missing = [h for h in handles if by_handle.get(h, 0) == 0]
    if missing:
        print(f"# note: 0 posts for {', '.join('@'+m for m in missing)} "
              "(private, misspelled, or nothing in the window).", file=sys.stderr)
    print(str(out_path))  # stdout = the dataset path, for the next step to consume


if __name__ == "__main__":
    main()
