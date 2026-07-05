# scripts/

Tooling for the reel-producer agent.

## `ytdl.py` — paste a link, get the media filed correctly

Downloads media from any yt-dlp-supported site (YouTube, TikTok, Instagram Reels, X, ...)
with the right format and filename, into the right `marketing/assets/` folder. This is the
deterministic half of the `fetch-media` skill: the skill decides *when* to call it, this
decides *how*.

### Prereqs
`yt-dlp` and `ffmpeg` must be on your PATH. Install yt-dlp with `pip install yt-dlp` if
missing.

### Usage (run from your project root)

```bash
python scripts/ytdl.py <kind> "<url>" [--subject "short-slug"]
```

| kind | what you get | lands in |
|------|--------------|----------|
| `music` | MP3, best audio | `marketing/assets/music/` (tagged `ref`) |
| `video` | MP4, best <=1080p | `marketing/assets/_inbox/` (unfiled; move it into b-roll/etc.) |
| `reference` | MP4 <=1080p + `.info.json` sidecar | `marketing/assets/reference-clips/` (competitor study) |

Examples:

```bash
python scripts/ytdl.py music "https://youtu.be/xxxxxxxx"
python scripts/ytdl.py video "https://youtu.be/xxxxxxxx" --subject "campus-golden-hour"
python scripts/ytdl.py reference "https://www.tiktok.com/@someone/video/123"
```

Filenames follow the asset-tree naming convention `YYYY-MM-DD_<type>_<subject>.ext`. If you
don't pass `--subject`, it's derived from the media title. The script prints the final saved
path on success.

### Music is reference-only

Audio pulled from YouTube is a copyright gray area. Downloads are tagged `ref` (scratch /
reference track) and are **not cleared for publishing**. Clear a license before any track
goes into a published Reel.

## `fetch-image.py` — grab a real still off the web (logo / photo / stock)

The image counterpart to `ytdl.py`: pulls a **still image** — a real brand logo, a stock photo,
a photo of a person/thing — and files it under `marketing/assets/` with a convention name. Use it
instead of hand-drawing a logo in CSS. Deterministic half of the `fetch-image` skill (skill decides
*when*, this decides *how*).

### Prereqs
Python 3 + an internet connection. **No pip installs, no API keys** — stdlib `urllib` only, and
the two convenience sources (Simple Icons, Openverse) are keyless.

### Usage (run from your project root)

```bash
python scripts/fetch-image.py url "<IMAGE_URL>" --subject <slug>   # any direct image URL
python scripts/fetch-image.py logo <slug> [--color FF6B6B]         # brand mark (Simple Icons)
python scripts/fetch-image.py stock "<query>" --n 3                # CC photos (Openverse)
```

| mode | what you get | source |
|------|--------------|--------|
| `url` | any direct image (png/jpg/webp/svg/gif); rejects HTML pages / non-images | the URL you give it |
| `logo` | official brand-mark SVG, optional hex tint; 404 → prints a `url`-mode fallback hint | Simple Icons CDN (keyless) |
| `stock` | top N CC-licensed photos + their license/creator/source on stderr | Openverse API (keyless) |

Lands in `marketing/assets/graphics/` as `YYYY-MM-DD_gfx_<subject>.<ext>`. Add `--brand` to route
your brand's **own** mark to `marketing/assets/brand-assets/` with a stable, date-less `brand_<subject>.<ext>`.
The script prints the saved absolute path(s) on success.

For a **screenshot of a page / article / tweet**, or to harvest a page's own images, use
`npx hyperframes capture <url>` instead. To cut an unwanted background out of a downloaded photo,
`npx hyperframes remove-background <in.jpg> -o <out.png>`.

**Licensing:** third-party logos/screenshots ride the editorial/parody fair-use lane; for stock,
prefer the license-clean sources and keep attribution where a CC license asks (the `stock` mode
prints it). You make the final call before anything publishes.

## `grab-frame.py` — pull a still out of a reel for a thumbnail / cover

The frame hands of the `create-thumbnail` skill. Extracts stills from a **local** reel export (the
web-still counterpart is `fetch-image.py`). Two modes; ffmpeg does the work, wrapped in Python so it
runs inside the reel-producer agent's `Bash(python:*)` scope.

### Prereqs
`ffmpeg` and `ffprobe` must be on your PATH (`ytdl.py` needs them too). No pip installs, no API
keys.

### Usage (run from your project root)

```bash
python scripts/grab-frame.py candidates "marketing/reels/<slug>/export.mp4" --n 8
python scripts/grab-frame.py at "marketing/reels/<slug>/export.mp4" 0:07 -o marketing/animations/<slug>/cover/_assets/face.png
```

| mode | what you get | lands in |
|------|--------------|----------|
| `candidates <video> [--n 8]` | N evenly-spaced JPEG stills (skips the first/last ~8%) to eyeball and pick from; each frame's timestamp is printed on stderr | a `_frames/` folder next to the video (override with `-o`) |
| `at <video> <timestamp>` | that ONE frame, full-res PNG (or jpg if you name one) | `-o <path>` (default: `_frames/pick_<ts>.png` next to the video) |

Timestamps accept seconds (`7.5`), `mm:ss` (`0:07`), or `hh:mm:ss`. Video and output paths may be
repo-relative or absolute. The workflow: `candidates` -> Read the stills, pick the best face ->
`at <that ts>` into the cover card's `_assets/`. The script prints saved absolute path(s) on success.

## `review.py` — watch a rendered reel and critique it

Gives the reel-producer agent **eyes on the finished video** — the sense it never had. Feed it the
exported reel and it grades the render against the MVES rubric (pacing > b-roll > captions >
effects), timestamped, with the #1 check being *do the first-4s visuals illustrate the spoken
hook*. This is the deterministic half of the `reel-review` skill.

### The input: the exported `.mp4`

Vyra keeps renders in its cloud with **no export API**, so the render can't be pulled
automatically. Export the final reel (Vyra "Export", or from CapCut) and drop it at
`marketing/reels/<slug>/export.mp4` first. One drag-and-drop.

### Usage (run from your project root)

```bash
python scripts/review.py "marketing/reels/<slug>/export.mp4" \
    --script "marketing/reels/<slug>/script.md" \
    --out    "marketing/reels/<slug>/review.md"
```

Two engines via `--engine`:

| engine | what it does | needs |
|--------|--------------|-------|
| `gemini` (default) | uploads the whole mp4 (video + audio + motion) to Google Gemini; returns a timestamped critique. The high-fidelity one — judges pacing/jarring cuts/AV-sync a still can't. | `GEMINI_API_KEY` env + `pip install google-genai` |
| `frames` | extracts stills (dense 4 fps for 0-8s, 1 fps after) into a temp dir and prints an ordered `[mm:ss] -> path` manifest; the **agent** then Reads the frames and writes the critique. | ffmpeg only (no key, no dep) |

`--model` bumps the Gemini model (default `gemini-2.5-flash`). If the key or `google-genai` is
missing, the script says so and points you to `--engine frames`.

### Prereqs & cost

`ffmpeg` on PATH (both engines). Gemini engine also needs a free key from
`https://aistudio.google.com/apikey` (`setx GEMINI_API_KEY <key>`, reopen the shell) and
`pip install google-genai`. A ~60s reel is ~18k video tokens; at a few reels/day this sits inside
Gemini 2.5 Flash's **free tier** (note: free-tier inputs may be used by Google to improve models —
fine for public marketing reels).

## Git

Downloaded binaries land under `marketing/assets/**`, which `marketing/.gitignore` keeps out
of the repo. Nothing you download here gets committed. `review.py`'s frame stills go to an OS
temp dir (never the repo); `review.md` is tracked text under `marketing/reels/<slug>/`.
