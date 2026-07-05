# Reel Studio

A full **talking-head Reel production pipeline** for Claude Code, packaged as a plugin. Install it,
fill in one `brand.md` file, and a `reel-producer` subagent can script, cut, review, animate,
thumbnail, fetch media for, and research short-form Reels for your account — following Mino Lee's
Minimum Viable Editing Strategy (MVES) and a distilled hook/scripting/packaging doctrine.

It does the legwork. You review and post. It never posts anything itself.

> This is a genericized template. The *method* ships in the skills; the *brand* (your voice,
> audience, positioning, look) is yours to set in `brand.md`.

---

## What's inside

**10 skills** (invoke with `/reel-studio:<name>` or let the `reel-producer` agent pick):

| Skill | What it does |
|---|---|
| `reel-scripting` | Concept → hook → script → shot list, in your brand voice |
| `reel-editing` | The MVES cutting SOP: kill dead space, b-roll cadence, captions, music. Drives Vyra; always writes a `build.md` |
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

**Always needed for any video/audio skill — put on your PATH:**
- `ffmpeg` + `ffprobe` — https://ffmpeg.org/download.html
- `yt-dlp` — `pip install yt-dlp` (for `fetch-media`)

**Python deps:**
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

### 5. Vyra (optional — the editing "hands")
`reel-editing` drives [Vyra](https://usevyra.com) (bundled as an MCP) to assemble the timeline. It
needs your own Vyra account/auth. **Without Vyra**, the skills still produce a complete `build.md`
edit-decision-list you (or CapCut, ~2 min) can execute by hand — nothing is blocked.

---

## Use it

Ask the `reel-producer` agent, or invoke a skill directly:
```
> use the reel-producer agent to script a Day-1 reel about <topic>
> /reel-studio:reel-editing   (once footage exists)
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
