"""Fetch still images off the web into the marketing/ asset tree with correct naming.

The reel-producer agent's image hands. Sibling to ytdl.py (which does video/audio). This
pulls a still image — a logo, a stock photo, a photo of a person/thing, a meme template —
and files it in the right folder with a dated, convention-matching filename. Use it
instead of hand-drawing a logo in CSS: get the real one.

modes:
  url    <IMAGE_URL>  -> download any direct image URL (png/jpg/webp/svg/gif)
  logo   <slug>       -> official brand mark SVG from the Simple Icons CDN (keyless)
  stock  <query>      -> top CC-licensed photos from the Openverse API (keyless)

All three land in marketing/assets/graphics/ as  YYYY-MM-DD_gfx_<subject>.<ext>
(lowercase, hyphen-inside-token, underscore-between-token — the asset-tree naming convention).
Pass --brand to route your brand's OWN logo/wordmark/icon to marketing/assets/brand-assets/
with a stable, date-less name (brand_<subject>.<ext>) instead.

The script prints the saved absolute path(s) to stdout and dies with `error: ...` on stderr.

Prereqs: Python 3 + an internet connection. No pip installs, no API keys.

Usage (run from your project root):
  python scripts/fetch-image.py url "https://upload.wikimedia.org/.../Tinder_logo.svg" --subject tinder
  python scripts/fetch-image.py logo tinder --color FF6B6B
  python scripts/fetch-image.py logo mybrand --brand --subject logo-primary   # your own mark
  python scripts/fetch-image.py stock "college students on phone" --n 2

Finding a URL: for anything not covered by `logo`, WebSearch the subject, open a good
source page (Wikimedia Commons SVGs and official press kits are exact + license-clean),
grab the DIRECT image URL, and feed it to `url`. For a screenshot of a web page / article /
tweet, or to harvest every image off a page, use `npx hyperframes capture <url>` instead.

Licensing: these Reels are editorial / commentary / parody, so third-party logos and
screenshots sit in a fair-use lane — but prefer license-clean sources for stock (Openverse
CC, Wikimedia) and keep attribution where a CC license asks for it. You make the call.
"""

import argparse
import datetime as _dt
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

# Output/anchor root: $REEL_STUDIO_ROOT if set, else the current working directory (your project).
PROJECT_ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()
ASSETS = PROJECT_ROOT / "marketing" / "assets"
GRAPHICS = ASSETS / "graphics"
BRAND = ASSETS / "brand-assets"

# A real browser UA — Simple Icons / Wikimedia / many CDNs 403 a bare urllib agent.
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

SIMPLE_ICONS_CDN = "https://cdn.simpleicons.org"
OPENVERSE_API = "https://api.openverse.org/v1/images/"

# Content-Type -> file extension for images we accept.
CONTENT_TYPE_EXT = {
    "image/svg+xml": "svg",
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
    "image/avif": "avif",
}
# Magic-byte sniffing as a fallback when Content-Type is missing/wrong.
MAGIC = [
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"RIFF", "webp"),   # RIFF....WEBP; good enough combined with the WEBP check below
]


def die(msg: str, code: int = 1) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def slugify(text: str) -> str:
    """lowercase, hyphen-separated, ascii-ish, trimmed to a sane length."""
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text[:60] or "image"


def sniff_ext(data: bytes, content_type: str, url: str) -> str:
    """Best guess at the image extension from Content-Type, magic bytes, then URL suffix."""
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in CONTENT_TYPE_EXT:
        return CONTENT_TYPE_EXT[ct]
    head = data[:16]
    # SVG is text; sniff for a leading <svg or <?xml.
    if b"<svg" in data[:512].lower() or head.lstrip().lower().startswith(b"<?xml"):
        return "svg"
    for sig, ext in MAGIC:
        if head.startswith(sig):
            if ext == "webp" and b"WEBP" not in data[:16]:
                continue
            return ext
    suffix = Path(urlparse(url).path).suffix.lower().lstrip(".")
    if suffix in {"png", "jpg", "jpeg", "webp", "gif", "svg", "avif"}:
        return "jpg" if suffix == "jpeg" else suffix
    return ""


def looks_like_html(data: bytes) -> bool:
    head = data[:512].lstrip().lower()
    return head.startswith(b"<!doctype html") or head.startswith(b"<html")


def fetch_bytes(url: str, accept: str = "image/*,*/*", timeout: int = 45):
    """GET a URL with a browser UA. Returns (data, content_type). Dies on network error."""
    req = Request(url, headers={"User-Agent": UA, "Accept": accept})
    try:
        with urlopen(req, timeout=timeout) as resp:
            return resp.read(), resp.headers.get("Content-Type", "")
    except HTTPError as e:
        die(f"HTTP {e.code} fetching {url}")
    except (URLError, TimeoutError) as e:
        die(f"could not fetch {url}: {e}")


def dest_for(brand: bool, dest_rel: str) -> Path:
    if dest_rel:
        d = (ASSETS / dest_rel).resolve()
        # Keep writes inside the asset tree.
        if ASSETS.resolve() not in d.parents and d != ASSETS.resolve():
            die(f"--dest must be inside marketing/assets/ (got {dest_rel})")
        return d
    return BRAND if brand else GRAPHICS


def filename(subject: str, ext: str, brand: bool) -> str:
    subject = slugify(subject)
    if brand:
        # Brand assets are stable -> no date, brand_ prefix.
        return f"brand_{subject}.{ext}"
    date = _dt.date.today().isoformat()  # YYYY-MM-DD at run time
    return f"{date}_gfx_{subject}.{ext}"


def save(data: bytes, subject: str, ext: str, brand: bool, dest_rel: str) -> Path:
    dest = dest_for(brand, dest_rel)
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / filename(subject, ext, brand)
    out.write_bytes(data)
    return out.resolve()


# ---- modes ---------------------------------------------------------------

def do_url(args) -> "None":
    data, ct = fetch_bytes(args.url)
    if looks_like_html(data):
        die("that URL returned an HTML page, not an image. Open it in a browser, "
            "find the DIRECT image link (right-click > copy image address), and use that.")
    ext = sniff_ext(data, ct, args.url)
    if not ext:
        die("could not tell this is an image (no image Content-Type or signature). "
            "Make sure it's a direct link to a .png/.jpg/.svg/.webp file.")
    subject = args.subject or Path(urlparse(args.url).path).stem or "image"
    out = save(data, subject, ext, args.brand, args.dest)
    print(str(out))


def do_logo(args) -> "None":
    slug = args.slug.strip().lower()
    url = f"{SIMPLE_ICONS_CDN}/{quote(slug)}"
    if args.color:
        url += f"/{args.color.lstrip('#')}"
    req = Request(url, headers={"User-Agent": UA, "Accept": "image/svg+xml,*/*"})
    try:
        with urlopen(req, timeout=30) as resp:
            data = resp.read()
    except HTTPError as e:
        if e.code == 404:
            die(f"'{slug}' is not in Simple Icons. Fall back to `url` mode: WebSearch "
                f"the logo, grab a direct image URL (a Wikimedia Commons SVG is ideal), "
                f"and run: fetch-image.py url \"<URL>\" --subject {slugify(slug)}")
        die(f"HTTP {e.code} fetching {url}")
    except (URLError, TimeoutError) as e:
        die(f"could not reach the Simple Icons CDN: {e}")
    if b"<svg" not in data[:512].lower():
        die("Simple Icons did not return an SVG; try `url` mode with a found URL.")
    subject = args.subject or slug
    out = save(data, subject, "svg", args.brand, args.dest)
    print(str(out))


def do_stock(args) -> "None":
    q = quote(args.query)
    api = f"{OPENVERSE_API}?q={q}&page_size={max(1, args.n)}&license_type=all"
    raw, _ = fetch_bytes(api, accept="application/json", timeout=45)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        die("Openverse returned a non-JSON response.")
    results = payload.get("results") or []
    if not results:
        die(f"no Openverse results for '{args.query}'. Try a broader query, or use "
            f"`url` mode with a direct image URL you found.")
    base_subject = args.subject or args.query
    saved = []
    for i, item in enumerate(results[: args.n], start=1):
        img_url = item.get("url")
        if not img_url:
            continue
        data, ct = fetch_bytes(img_url)
        if looks_like_html(data):
            continue
        ext = sniff_ext(data, ct, img_url) or "jpg"
        subject = f"{slugify(base_subject)}-{i:02d}"
        out = save(data, subject, ext, args.brand, args.dest)
        saved.append(out)
        lic = item.get("license", "?")
        lic_ver = item.get("license_version", "")
        creator = item.get("creator", "unknown")
        src = item.get("foreign_landing_url", img_url)
        print(str(out))
        print(f"  license: CC {lic} {lic_ver} | by {creator} | {src}", file=sys.stderr)
    if not saved:
        die("Openverse results could not be downloaded as images.")


def main() -> "None":
    parser = argparse.ArgumentParser(
        description="Download still images into the marketing/ asset tree.",
    )
    sub = parser.add_subparsers(dest="mode", required=True)

    def add_common(p):
        p.add_argument("--subject", default=None,
                       help="short subject for the filename (default: derived)")
        p.add_argument("--brand", action="store_true",
                       help="route to marketing/assets/brand-assets/ with a stable, "
                            "date-less name (use only for your brand's OWN assets)")
        p.add_argument("--dest", default=None,
                       help="override destination, relative to marketing/assets/ "
                            "(e.g. 'graphics' — must stay inside the asset tree)")

    p_url = sub.add_parser("url", help="download a direct image URL")
    p_url.add_argument("url", help="direct link to an image file")
    add_common(p_url)

    p_logo = sub.add_parser("logo", help="brand mark SVG from the Simple Icons CDN")
    p_logo.add_argument("slug", help="brand slug, e.g. tinder / instagram / apple")
    p_logo.add_argument("--color", default=None,
                        help="hex tint without # (e.g. FF6B6B); default = brand color")
    add_common(p_logo)

    p_stock = sub.add_parser("stock", help="CC-licensed photos from Openverse")
    p_stock.add_argument("query", help="what to search for")
    p_stock.add_argument("--n", type=int, default=3, help="how many to download (default 3)")
    add_common(p_stock)

    args = parser.parse_args()
    {"url": do_url, "logo": do_logo, "stock": do_stock}[args.mode](args)


if __name__ == "__main__":
    main()
