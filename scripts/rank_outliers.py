"""Rank scraped IG posts by a per-account BREAKOUT multiplier and pick the winners.

Step 2 of the `viral-research` skill. Reads the dataset.json from ig_scrape.py and finds the
statistical outliers -- the posts that beat their OWN account's median engagement by the biggest
multiple. That normalization is the whole point: a 2k-follower account's post that hit 13x its
median is a stronger signal of a repeatable, format-driven win than a huge account's biggest post.
Raw likes would just re-rank accounts by follower count.

  breakout(post) = engagement(post) / median(engagement of that handle's posts)
  engagement     = likesCount + commentsCount

Writes picks.json (the top N, with everything the breakdown step needs) and prints a table.

Usage (run from your project root):
  python scripts/rank_outliers.py marketing/research/_runs/<date>-<niche>/dataset.json
  python scripts/rank_outliers.py <dataset.json> --top 15 --per-handle 4
"""

import argparse
import json
import os
import statistics
import sys
from pathlib import Path

# Output/anchor root: $REEL_STUDIO_ROOT if set, else the current working directory (your project).
PROJECT_ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()


def die(msg: str, code: int = 1) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def classify(post: dict) -> str:
    """Apify `type` is Image / Video / Sidecar -> our reel / carousel / image."""
    t = (post.get("type") or "").lower()
    if t == "video":
        return "reel"
    if t == "sidecar":
        return "carousel"
    return "image"


def engagement(post: dict) -> int:
    # Clamp likes: Apify returns -1 (or null) when a creator HIDES their like count.
    return max(0, int(post.get("likesCount") or 0)) + int(post.get("commentsCount") or 0)


def valid_likes(post: dict) -> bool:
    """True only if the post has a trustworthy, positive like count.

    Hidden likes come back as -1/null and a genuine 0 on an established account is almost always
    a scrape artifact -- either way the engagement number can't be trusted, so the post can't be a
    fair outlier and it would pollute the per-account median. We drop it from ranking.
    """
    lc = post.get("likesCount")
    try:
        return lc is not None and int(lc) > 0
    except (TypeError, ValueError):
        return False


def views(post: dict) -> int:
    return max(0, int(post.get("videoViewCount") or 0))


def valid_views(post: dict) -> bool:
    """True only for reels with a trustworthy, positive view count.

    Only videos carry a view count; images/carousels come back as null. A 0/null count can't be
    trusted and would pollute the per-account view median, so it's excluded from the view metric.
    """
    vc = post.get("videoViewCount")
    try:
        return vc is not None and int(vc) > 0
    except (TypeError, ValueError):
        return False


def main() -> "None":
    parser = argparse.ArgumentParser(description="Rank IG posts by per-account breakout multiplier.")
    parser.add_argument("dataset", help="path to dataset.json from ig_scrape.py")
    parser.add_argument("--top", type=int, default=15, help="how many winners to keep (default 15)")
    parser.add_argument("--per-handle", type=int, default=None,
                        help="cap picks per handle so one account can't dominate (default: no cap)")
    parser.add_argument("--min-posts", type=int, default=3,
                        help="handles with fewer posts than this get a low-confidence flag (default 3)")
    parser.add_argument("--out", default=None,
                        help="picks.json path (default: alongside the dataset)")
    args = parser.parse_args()

    ds_path = Path(args.dataset)
    if not ds_path.is_absolute():
        ds_path = (PROJECT_ROOT / ds_path).resolve()
    if not ds_path.exists():
        die(f"dataset not found: {ds_path}. Run ig_scrape.py first.")
    all_posts = json.loads(ds_path.read_text(encoding="utf-8"))
    if not isinstance(all_posts, list) or not all_posts:
        die("dataset is empty. No posts scraped (check handles / window / token).")

    # Drop posts with hidden/untrustworthy like counts before anything else -- they'd otherwise
    # pollute the median AND rank on a phantom breakout (a "0 likes, 4x" pick is misleading).
    posts = [p for p in all_posts if valid_likes(p)]
    hidden = len(all_posts) - len(posts)
    if not posts:
        die(f"all {len(all_posts)} posts have hidden/zero like counts -- nothing rankable.")

    # Group by account and compute each account's own baseline.
    by_handle = {}
    for p in posts:
        by_handle.setdefault(p.get("ownerUsername") or "?", []).append(p)
    medians = {h: statistics.median([engagement(p) for p in ps]) for h, ps in by_handle.items()}

    # Second baseline, views instead of engagement. Only reels with a real view count feed the
    # per-handle view median, so images/carousels never dilute it. Side-by-side with engagement.
    view_by_handle = {}
    for p in posts:
        if valid_views(p):
            view_by_handle.setdefault(p.get("ownerUsername") or "?", []).append(p)
    view_medians = {h: statistics.median([views(p) for p in ps]) for h, ps in view_by_handle.items()}

    scored = []
    for p in posts:
        h = p.get("ownerUsername") or "?"
        med = medians[h]
        eng = engagement(p)
        # If a handle's median is 0 (very low-engagement account), fall back to raw engagement as
        # the multiplier so those posts still sort sanely instead of dividing by zero.
        breakout = (eng / med) if med > 0 else float(eng)
        # View breakout: only defined for reels that carry a view count; None otherwise.
        if valid_views(p):
            v = views(p)
            vmed = view_medians.get(h, 0)
            view_breakout = round((v / vmed) if vmed > 0 else float(v), 2)
        else:
            v = None
            view_breakout = None
        scored.append({
            "ownerUsername": h,
            "url": p.get("url"),
            "type": classify(p),
            "breakout": round(breakout, 2),
            "view_breakout": view_breakout,
            "engagement": eng,
            "views": v,
            "likesCount": int(p.get("likesCount") or 0),
            "commentsCount": int(p.get("commentsCount") or 0),
            "videoViewCount": p.get("videoViewCount"),
            "timestamp": p.get("timestamp"),
            "caption": (p.get("caption") or "").strip(),
            "videoUrl": p.get("videoUrl"),
            "displayUrl": p.get("displayUrl"),
            "images": p.get("images") or [],
            "handle_median": med,
            "handle_post_count": len(by_handle[h]),
            "low_confidence": len(by_handle[h]) < args.min_posts,
        })

    scored.sort(key=lambda x: x["breakout"], reverse=True)

    if args.per_handle:
        capped, seen = [], {}
        for s in scored:
            seen[s["ownerUsername"]] = seen.get(s["ownerUsername"], 0)
            if seen[s["ownerUsername"]] < args.per_handle:
                capped.append(s)
                seen[s["ownerUsername"]] += 1
        scored = capped

    picks = scored[: args.top]
    for i, pk in enumerate(picks, 1):
        pk["rank"] = i

    out_path = Path(args.out) if args.out else ds_path.parent / "picks.json"
    if not out_path.is_absolute():
        out_path = (PROJECT_ROOT / out_path).resolve()
    if out_path.exists() and out_path.samefile(ds_path):
        die("choose a picks output separate from the dataset")
    out_path.write_text(json.dumps(picks, indent=2, ensure_ascii=False), encoding="utf-8")

    hidden_note = f" ({hidden} dropped: hidden/zero likes)" if hidden else ""
    print(f"# {len(posts)} rankable posts{hidden_note}, {len(by_handle)} handles -> "
          f"top {len(picks)} by breakout", file=sys.stderr)
    print(f"{'#':>2}  {'breakout':>8}  {'likes':>7}  {'views':>8}  {'view_x':>7}  {'type':<8}  handle",
          file=sys.stderr)
    for pk in picks:
        flag = " (low-n)" if pk["low_confidence"] else ""
        vx = f"{pk['view_breakout']}x" if pk["view_breakout"] is not None else "-"
        vc = f"{pk['views']}" if pk["views"] is not None else "-"
        print(f"{pk['rank']:>2}  {pk['breakout']:>7}x  {pk['likesCount']:>7}  {vc:>8}  {vx:>7}  "
              f"{pk['type']:<8}  @{pk['ownerUsername']}{flag}", file=sys.stderr)
    print(str(out_path))  # stdout = picks path for the breakdown step


if __name__ == "__main__":
    main()
