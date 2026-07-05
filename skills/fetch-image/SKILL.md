---
name: fetch-image
description: >-
  Find and download a still image off the web into marketing/assets/ for use as a video
  asset — a real brand logo, a stock photo, a photo of a person/thing, or a screenshot of
  a web page / article / tweet — and optionally cut its background out. Use when a beat
  needs a real picture instead of a hand-drawn CSS stand-in, or you're asked to "grab me
  an image / logo / screenshot of X". Stills = this skill; links to video/audio = fetch-media.
allowed-tools: Bash, Read, Glob, Grep, Write, Edit, WebSearch, WebFetch
---

# Fetch image

Get a **real** still off the internet and file it in the asset tree, so it can go on the
Vyra timeline or into a Hyper Frames animation beat. This is the tool that replaces the
manual loop: *Google an image → judge it → download it → drop it in → edit around it.*

**Read `brand.md` (your project root) first** for voice, audience, and positioning.

**Never hand-draw a trademark.** If a beat needs the Tinder logo, the App Store badge, a
competitor's wordmark, a public figure's face, or a news screenshot — fetch the real one.
Recreating a logo as a CSS letter-in-a-circle looks cheap and is the exact problem this
skill exists to kill.

## The flow

### 1. Find the image
- **Common app / tech / company brand mark?** Skip searching — go straight to `logo` mode
  (step 2). Simple Icons covers thousands of brands (tinder, hinge, instagram, apple,
  facebook, tiktok, x, spotify, ...).
- **Anything else** (full-color logo, a person, a product, a meme, a specific photo): use
  `WebSearch` for the subject, then `WebFetch` a promising result page and pull out the
  **direct image URL** (the `og:image`, or an `<img src>` ending in `.png/.jpg/.svg/.webp`).
  Prefer sources that are exact and license-clean: **Wikimedia Commons** (SVG logos, public
  figures), **official press / brand kits**, Openverse.
- **A web page, news article, or tweet itself** (you want a screenshot, or every image off a
  page): use `npx hyperframes capture` (step 2, screenshot path).
- **Generic stock photography** (b-roll-ish "students on a phone"): use `stock` mode.

`WebFetch` returns text, not binary — it's for **finding** the URL, never for saving the
image. The download always goes through the script or `capture`.

### 2. Acquire it
Run from the repo root. Every mode prints the saved absolute path — **report it back**.

```bash
# Direct image URL you found (the workhorse):
python "${CLAUDE_PLUGIN_ROOT}/scripts/fetch-image.py" url "<IMAGE_URL>" --subject <slug>

# Common brand mark (official SVG, keyless), optionally tinted:
python "${CLAUDE_PLUGIN_ROOT}/scripts/fetch-image.py" logo <slug> [--color FF6B6B] [--subject <slug>]

# CC-licensed stock photos (keyless), N results:
python "${CLAUDE_PLUGIN_ROOT}/scripts/fetch-image.py" stock "<query>" --n 3
```

For a **screenshot of a page / article / tweet**, or to **harvest a page's own logos+images**:
```bash
npx hyperframes capture "<url>" --max-screenshots 8 --json
```
`capture` builds a small project whose folder holds the page screenshots **and** the images/
SVGs it downloaded off the page. Copy the one(s) you want into `marketing/assets/graphics/`
(you can Write under `marketing/`) with a convention name: `YYYY-MM-DD_gfx_<subject>.<ext>`.

**Where files land:** `logo`/`url`/`stock` → `marketing/assets/graphics/`. For your OWN
brand mark (not a third party), add `--brand` to route it to `marketing/assets/brand-assets/`
with a stable, date-less `brand_<subject>.<ext>` name.

**If `logo <slug>` 404s:** the script tells you to fall back to `url` mode — do exactly that
(WebSearch → direct URL → `url`). Don't give up and draw it.

### 3. Cut the background out (only if needed)
If the image has an **unwanted background** — a person, a product shot, anything that should
float on the timeline — matte it to a transparent PNG:
```bash
npx hyperframes remove-background "<in.jpg>" -o marketing/assets/graphics/<slug>_cutout.png
```
Skip this for logos that are **already transparent** (most SVGs / PNGs from Wikimedia and
press kits). Only raster subjects need it. First run downloads a small model.

### 4. Put it in the edit
- **Vyra Reel** (the usual case): the file is now under `marketing/assets/**`, an allowed
  dir — bring it in through the normal `reel-editing` flow (`importFromAllowedDir`), then
  place / scale / position it on the timeline.
- **Hyper Frames animation beat**: drop the file into the beat project's `_assets/` folder
  and reference it with a **relative** path — `<img src="./_assets/tinder.svg">` — replacing
  any CSS lettermark. Local file only: compositions must not fetch over the network at render
  time. See the `reel-animation` skill and `marketing/animations/_template/index.html`.

## Licensing (flag, don't block)
These Reels are typically editorial / commentary / parody, so third-party **logos and screenshots**
sit in a fair-use lane — fine to use. For **stock photos**, prefer license-clean sources
(Openverse CC, Wikimedia) and keep attribution where a CC license requires it (`stock` mode
prints the license + creator + source for each result). When something's a close call,
surface it — the creator makes the final call. You never post; this is prep.

## Guardrails
- You only Write/Edit under `marketing/` — which is where every download lands.
- Downloads are **prep, not publishing.** Follow the gating in `brand.md` for when content can go live.
- Stills = this skill. A **link to a video / song / competitor reel** = `fetch-media` instead.
