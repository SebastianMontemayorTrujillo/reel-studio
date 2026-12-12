# Reel Studio

Edit a full video and save the best moments as shorts in one local project.
Trim and rearrange clips, search subtitles, reframe the picture and export
several sizes together. The visual editor works offline. The optional Claude
Code plugin adds scripting, research, review and production tools.

![Reel Studio on the bundled harbor project](docs/studio.png)

## Open the editor

Install Python 3.10+ and FFmpeg 5.1+ with ffprobe, libx264, AAC and libass.
From this folder, run the first command to try the bundled ten-second example.
Use the second command for your own footage.

```bash
python scripts/studio.py
python scripts/studio.py interview.mp4 closeup.mp4 --project .reel-studio/interview
```

Open the private URL printed in the terminal. Keep the terminal open while
editing. Press **Space** to play, **S** to split, **I** and **O** to mark a
passage, then **Create short**. Export a vertical draft to check the crop.
Run the same command again to resume. Browser imports are local copies.

[Editor guide](docs/studio.md) · [Performance results and roadmap](tasks/plan.md) · [Implementation plan](docs/superpowers/plans/2026-12-12-studio.md)

## Render locally

Make an MP4 directly from a recording or a sequence of clips. In Claude Code, try
`/reel-studio:reel-render Make a draft from take.mov, trim pauses and show me the cuts.`

With Python 3.10+ and FFmpeg 5.1+ installed, you can also run these commands from
the checkout. Local rendering and frame review need no API keys or Python packages.

```bash
python scripts/render.py take.mov --remove-silence --quality draft -o cut.mp4
python scripts/review.py cut.mp4 --engine frames --max-edge 720 --board review.html
python scripts/render.py take.mov --remove-silence --aspect 9:16,4:5,1:1,16:9 -o export.mp4
```

Open `review.html` beside the draft to jump to frames and export timestamped notes.
Check the cut before the final command. For finer control, save a plan with
`--dry-run`, adjust the kept spans and render with `--plan`.
See the [local editing guide](scripts/README.md#render-a-video-locally) for
montages, picture-in-picture, music, multilingual captions and repeat exports.

## Claude Code plugin

Configure the optional plugin with your own voice, audience and positioning in
`brand.md`. Its `reel-producer` subagent can prepare scripts, cuts and publishing
materials. You review the work and publish it yourself.

### What's inside

**11 skills** (invoke with `/reel-studio:<name>` or let the `reel-producer` agent pick):

| Skill | What it does |
|---|---|
| `reel-scripting` | Concept → hook → script → shot list, in your brand voice |
| `reel-editing` | Plans cuts, B-roll, captions and music and preserves decisions in `build.md` |
| `reel-render` | Renders previews or final MP4s locally, including timed overlays, transitions and batch exports |
| `reel-review` | Watches the rendered reel (Gemini native-video, or a keyless frame pass) and critiques it against the rubric |
| `reel-animation` | Renders a short on-brand 9:16 explainer animation to fill a b-roll gap (HyperFrames) |
| `create-thumbnail` | Makes the cover image: a clean face still + your series badge |
| `fetch-image` | Pulls a real logo / stock photo / screenshot off the web (keyless) |
| `fetch-media` | Paste a link → downloads the track/clip into your assets, correctly named |
| `marketing-content` | Caption, hashtag set, keyword-SEO, geotag, posting calendar |
| `niche-research` | Lightweight qualitative read on what's working in your niche |
| `viral-research` | Data-backed: scrapes competitor IG, ranks by breakout multiplier, breaks down winners |

Plus the **`reel-producer`** subagent that orchestrates them, the **content doctrine** under
`doctrine/`, and a **HyperFrames animation template** under `templates/`.

---

## Install

### 1. Add the plugin
```
/plugin marketplace add <this-repo-git-url-or-local-path>
/plugin install reel-studio@reel-studio-marketplace
```
(Local test: `/plugin marketplace add C:\path\to\reel-studio`)

This installs the skills, the `reel-producer` agent, and the Vyra MCP into your Claude Code.

### 2. Configure your brand (required)
Copy the config template to the root of the project where you'll make reels, and fill it in:
```
cp templates/brand.example.md ./brand.md
```
Every skill reads `brand.md` first. This is what makes the output sound like *you* and not a
generic template. Spend ten minutes here.

### 3. Install the tooling the plugin can't bundle
The skills call out to command-line tools. Install what you need for the skills you'll use:

**Video and audio tools**

Install [FFmpeg and ffprobe](https://ffmpeg.org/download.html) on your PATH.
Use a build with libx264 and AAC. Caption burn-in also needs libass.

**Optional Python dependencies**

```
pip install -r "<plugin-dir>/scripts/requirements.txt"
```
(`faster-whisper` for transcription, `google-genai` for the Gemini review engine, `yt-dlp`.)

**Node — for `reel-animation`, `create-thumbnail`, and `fetch-image` screenshots:**
- Node + `npx` on your PATH. The skills call `npx hyperframes ...`, which fetches the
  [HyperFrames](https://www.npmjs.com/package/hyperframes) engine on demand — no global install
  required. `reel-animation` is richest if you also have the HyperFrames skill pack, but it still
  renders from the bundled `templates/animations/_template` without it.

### 4. API keys (optional — the pipeline degrades gracefully)
See `.env.example`. Set these as OS environment variables (`setx NAME "value"` on Windows, then
reopen the shell):
- `GEMINI_API_KEY` — for `reel-review`'s default Gemini engine. Free key at
  https://aistudio.google.com/apikey. **Without it:** run review with `--engine frames` (no key,
  no dependency — the agent reads extracted stills itself).
- `APIFY_TOKEN` — only `viral-research` needs this (Instagram scraping via Apify, ~$0.11–0.18/run
  inside the free credit). Personal token from https://console.apify.com.

### 5. Vyra (optional)

For an active [Vyra](https://usevyra.com) project, connect its bundled MCP with
your own account. For local footage, `reel-render` can export directly. In both
cases `reel-editing` records the decisions in `build.md`.

---

## Use it

Ask the `reel-producer` agent, or invoke a skill directly:
```
> use the reel-producer agent to script a Day-1 reel about <topic>
> /reel-studio:reel-editing   (once footage exists)
> /reel-studio:reel-render Combine intro.mov and demo.mp4 with a short fade for Reels and YouTube
> /reel-studio:viral-research @competitor1 @competitor2
```

Output lands under `marketing/` in your current project by default (assets, reels, research). To
send it elsewhere, set `REEL_STUDIO_ROOT` to your project root, or run from that directory.

---

## Credits & licensing

- The editing SOP and the `doctrine/` files are distilled from **Mino Lee's** content course and
  ship here for members of that paid community. Do not redistribute the doctrine outside that
  community without his OK.
- The plugin scaffolding, scripts, and skills are MIT-licensed (see `plugin.json`).
- Third-party tools (ffmpeg, yt-dlp, HyperFrames, Vyra, Apify, Gemini) carry their own licenses and
  terms — you supply your own accounts/keys.
