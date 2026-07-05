---
name: viral-research
description: >-
  Find what's actually breaking out in a niche on Instagram and turn it into a "make this"
  pattern brief. Scrapes competitor handles (Apify), ranks posts by a per-account BREAKOUT
  multiplier, breaks down each winner (hook/format/transcript/why), and writes a dated report.
  Niche = whatever handles you feed it. Use when you want a data-backed read on what to post,
  not a quick web-search vibe check (that's niche-research).
allowed-tools: Read, Glob, Grep, Write, Edit, Bash, WebFetch
---

# Viral research (data-backed niche scan)

Reverse-engineer what's winning in a niche RIGHT NOW from real engagement data, and hand back
a pattern brief you can film against. Modeled on Jason Cooperson's `ig-competitor-research`
approach but built on this plugin's own scripts and your voice.

**Read `brand.md` (your project root) first** for the niche, voice, audience/funnel, and positioning.

**The one idea that makes this work:** rank posts by how far they beat *their own account's*
median, not by raw likes. A small account's `13x` post is a stronger, more repeatable signal than
a big account's biggest post. `rank_outliers.py` does this.

**Sibling skills:** this is the heavyweight *quantitative* tool (real posts, real outliers).
`niche-research` stays the lightweight *qualitative* web-search tool. Use whichever fits; they
complement.

## Before you start
- **`APIFY_TOKEN` must be in the env** (Apify → Settings → API & Integrations → Personal API token).
  If it's missing, `ig_scrape.py` will say so — stop and ask for it to be set. Don't fake data.
- Everything scraped/downloaded is **RESEARCH-ONLY**: study the patterns, never republish anyone's
  post, audio, or exact script. Model, don't copy.
- Intermediate data + media land under `marketing/research/_runs/` (gitignored). Only the final
  brief is committed.

## Pipeline (run from the repo root)

### 1. Pick the handle list
- Default: `marketing/research/competitor-list.md` (edit it to the niche you're scanning).
- Or pass handles inline. Give the run a `--niche` label so the run folder is readable.

### 2. Scrape
```
python "${CLAUDE_PLUGIN_ROOT}/scripts/ig_scrape.py" --handles-file marketing/research/competitor-list.md --niche <niche> --limit 30 --days 14
```
(or `python "${CLAUDE_PLUGIN_ROOT}/scripts/ig_scrape.py" @handle1 @handle2 --niche <niche>`)
Prints a per-handle count and the `dataset.json` path. Note any handles that returned 0 posts
(private / typo / nothing in the window) and report them.

### 3. Rank by breakout
```
python "${CLAUDE_PLUGIN_ROOT}/scripts/rank_outliers.py" "<dataset.json>" --top 15 --per-handle 4
```
`--per-handle` keeps one account from dominating. Prints the ranked table and writes `picks.json`.
Picks flagged `(low-n)` came from a handle with very few posts — treat their multiplier as soft.

### 4. Prep each winner's media
```
python "${CLAUDE_PLUGIN_ROOT}/scripts/post_media.py" "<picks.json>" --frames 8
```
Per pick, downloads the video (reels) + extracts keyframes, or the slides (carousels), into
`_runs/<run>/picks/<rank>-<handle>/`, and writes `breakdown_manifest.json`. IG CDN links expire in
hours, so run this right after scraping.

### 5. Transcribe the reels
For each reel folder that has a `video.mp4`:
```
python "${CLAUDE_PLUGIN_ROOT}/scripts/transcribe.py" "<...>/picks/<rank>-<handle>/video.mp4" --out "<...>/picks/<rank>-<handle>/transcript.md"
```

### 6. Break down each pick (this is your judgment, not a script)
For every pick, **Read** its `meta.json`, its frames/slides, and its `transcript.md`, then capture:
- **Hook** — the first line/frame. What makes someone stop? (from frame_00 + transcript open + caption)
- **Format** — Talking-Head Listicle / On-Screen Text / POV / Carousel / Tool-Reveal / etc. (from the frames)
- **Why it worked** — the mechanic: a comment-gated CTA, a sharp named pain + fix, borrowed authority,
  a specific-number proof, relatability. Be concrete.
- **The one thing to steal** — the transferable move, in your lane.

### 7. Write the brief
Save to `marketing/research/YYYY-MM-DD_viral-scan-<niche>.md`:
- **Pattern synthesis first** (the payload): the 3-5 recurring hooks / formats / CTAs across the
  winners, and the biggest breakouts. This is what changes what you film.
- **Per-pick cards**: rank, @handle, breakout ×, likes, type, hook, format, why it worked, the steal,
  and the post URL. Mark `(low-n)` picks.
- **Your move**: 2-4 concrete reel ideas these patterns suggest, in your lane and voice. Hand these to
  `reel-scripting` to actually write.

## The niche is just the handle list
Point `competitor-list.md` at whatever accounts fit your niche (see `brand.md`). Same skill, no code
change — swap the handle list to re-target.

## Guardrails
- **Model the pattern, never lift the asset.** Hooks/formats/structures only.
- **AI does the legwork; it never posts, DMs, or contacts creators.** The creator reviews and posts.
- Your voice on any derived scripts: follow `brand.md` (common default: **zero em/en dashes**). Apply
  any product positioning guardrails from `brand.md` to product content, and follow its content-gating.

## Report back
Lead with the pattern synthesis and the report path. Flag any 0-post handles, any `(low-n)` picks,
and whether Apify credit is running low. Keep it tight.
