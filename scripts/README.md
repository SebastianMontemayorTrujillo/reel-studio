# scripts/

Tooling for the reel-producer agent.

## Visual timeline

Run `python scripts/studio.py` for the demo or add video paths in playback
order. See the [editor guide](../docs/studio.md) for project storage, caption
search, short selections, private exports and troubleshooting.

## Render a video locally

Run these commands in your project. Substitute the plugin’s absolute `scripts/` path
when working outside the checkout. Python 3.10+ and FFmpeg 5.1+ with ffprobe, libx264
and AAC cover the local workflow. Burning captions also requires libass. The renderer
uses the Python standard library.

```bash
# 1. Review proposed trims. Save stdout as UTF-8 JSON.
python scripts/render.py take.mov --remove-silence --dry-run > edit.json

# 2. Adjust keep ranges as needed, then check a small draft.
python scripts/render.py --plan edit.json --quality draft -o cut.mp4

# 3. Optional. Transcribe the edited speech before adding music.
python scripts/transcribe.py cut.mp4 --language es --srt cut.srt --vtt cut.vtt --cache-dir .reel-cache

# 4. Correct the captions. Render from the originals, in two sizes.
python scripts/render.py --plan edit.json --captions cut.srt --aspect 9:16,4:5 -o export.mp4

# 5. Make a local review page beside the video.
python scripts/review.py export-9x16.mp4 --engine frames --max-edge 720 --cache-dir .reel-cache --board review.html
```

For a montage without a plan, use ordered files. This example loops and fades
a music bed over two muted clips.

```bash
python scripts/render.py harbor.mp4 lighthouse.mp4 --mute --music score.wav --music-db -3 --transition fade --transition-seconds 0.4 --aspect 9:16,1:1,16:9 -o harbor-cut.mp4
```

### Plan reference

Start with [edit.example.json](../templates/edit.example.json). Replace its example
paths with local videos. Paths are absolute or relative to `REEL_STUDIO_ROOT`
(default current working directory), even inside a nested JSON file. Use either
positional files or `--plan`. Command-line settings override plan values.
Clip flags apply to every main clip. Times are seconds except for the edited frame range.

| Field | Meaning |
|---|---|
| `clips` | Required array in playback order. Each object has a local video `file`. |
| `clips[].start`, `end` | Source bounds, excluding the end. Defaults to the entire clip. |
| `clips[].keep` | Optional ordered, non-overlapping source ranges such as `[[0,2],[3,6]]`. Intersected with start/end. |
| `clips[].remove_silence` | Optional alternative to `keep`. Analyze the first audio track at −30 dB, minimum 0.3 s and 0.08 s padding. `--dry-run` resolves this into editable ranges. Missing audio or an empty cut fails safely. |
| `clips[].speed`, `mute` | Pitch-preserving speed from 0.5 to 2, default 1. Mute suppresses that clip’s audio. Silent clips retain their place in the mix. |
| `clips[].fit`, `focus` | `cover` crops at a position from 0 (left/top) to 1 (right/bottom), default 0.5. `blur` preserves the full frame over a blurred fill. |
| `clips[].look` | `original`, `mono`, `warm` or `vivid`. |
| `transition`, `transition_seconds` | `cut` by default. `fade`, `wipeleft` and `slideleft` overlap adjacent clips and crossfade audio. The default overlap is 0.3 s at each join. |
| `overlays` | Optional array. Each muted video has `file`, optional source `start`, edited timeline `at`, `duration` and `layout` (`fill` or upper-right `inset`). Later layers appear above earlier ones. |
| `music`, `music_db` | Local track, looped with a fade at the end. Gain from −80 to 0 dB, default −18 dB. Check the balance and rights before use. |
| `captions` | Local SRT or VTT on the edited timeline. Burned above all video layers. Re-time after changing trims, overlaps or speed. |
| `range_frames` | Optional half-open edited frame interval. `[90, 180]` exports three seconds starting at 00:03. CLI `--range-frames 90:180` overrides it. The original timeline still determines caption timing, music and fades. |
| `quality`, `aspect` | `draft` or `final` (default), and a comma-separated aspect string. Defaults to `9:16`. |

| Aspect | Draft | Final |
|---|---|---|
| 9:16 | 540×960 | 1080×1920 |
| 4:5 | 432×540 | 1080×1350 |
| 1:1 | 540×540 | 1080×1080 |
| 16:9 | 960×540 | 1920×1080 |

The renderer targets SDR H.264 at 30 fps with AAC when the timeline has sound.
All cuts round to frame boundaries. One FFmpeg graph shares decoding, timing and
audio processing across selected sizes. Each size still needs its own encoder.
For limited memory, request one aspect at a time. Timelines with many separate
inputs open a decoder for each clip. For many cuts in one take, use `keep`.

Single exports use the exact `-o` name. Multi-format exports add suffixes such
as `-9x16.mp4`. Each MP4 has a local `.mp4.render.json` sidecar containing the
resolved plan, absolute source paths, settings and hashes. Keep it private.
Repeating the same command verifies input and output bytes and reuses matching
exports. For revisions use fresh names. `--force` re-encodes and replaces the
specified outputs after the batch passes stream, frame count and timing checks.
Use it after changing fonts. Original media is never an output target.

### Pauses and captions

`python scripts/silences.py take.mov --threshold -32 --min-silence 0.4 --padding 0.1 --json`
returns `duration`, `keep` and `cut` in source seconds. For custom detection settings,
place its `keep` array in the clip. The text report remains the default.

Install `scripts/requirements.txt` for transcription. PyAV is constrained below 19
because faster-whisper 1.2.1 uses the removed `metadata_errors` argument.
The first run downloads model weights. `transcribe.py` writes Markdown to stdout
and optionally `--out`. Combine `--srt` and `--vtt` in one pass. `--words-per-cue`
defaults to 3. A warning indicates estimated timing. The default English model
is `base.en`. `--language es` or `--language auto` selects multilingual `base` unless
`--model` overrides it. `--fast` uses greedy decoding and may reduce accuracy.
`--cache-dir .reel-cache` saves word timings for repeat runs and regrouping.
Keep that directory private. Always proofread before burning text into the video.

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

For both `candidates` and `review.py --engine frames`, add `--max-edge 720` to cap
the long edge without upscaling. Add `--cache-dir .reel-cache` for repeat passes.
Caches check input bytes, settings and JPEG hashes. The exact `at` command keeps
full resolution.

## `review.py` — watch a rendered reel and critique it

Gives the reel-producer agent **eyes on the finished video** — the sense it never had. Feed it the
exported reel and it grades the render against the MVES rubric (pacing > b-roll > captions >
effects), timestamped, with the #1 check being *do the first-4s visuals illustrate the spoken
hook*. This is the deterministic half of the `reel-review` skill.

Pass a local MP4 produced by `render.py`, downloaded via the Vyra MCP or exported
from an editor. For offline review, use the following command.

```bash
python scripts/review.py export.mp4 --engine frames --board review.html --max-edge 720
```

Open the HTML next to the MP4 in a modern browser. Select a frame to seek, add
notes and export Markdown before closing the tab. The page embeds the sampled
images and links to the video. Keep both together. If serving over HTTP, use a
server that supports byte ranges for seeking. This page and the CLI frame manifest
provide review tools. The agent or creator writes the critique.

### Gemini review

This sends footage and optional script text to Google. Use with the creator’s agreement.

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

### Tests

Run `python -m unittest discover -s tests -v` in the checkout. The suite generates
small test clips with FFmpeg and uses a test double for Whisper. No API calls,
third-party footage or model downloads are required.

### Git

Keep `marketing/assets/`, media exports, review boards, caches, sidecars and
temporary stills private. The plugin checkout ignores these default locations.
For other projects, add the same patterns to their own `.gitignore`.
