---
name: fetch-media
description: >-
  Download media from a pasted link (YouTube, TikTok, Instagram, X, ...) into the
  right marketing/assets/ folder with correct format and naming. Use when you paste a
  link and want a track for music, a clip as footage, or a competitor reel to study.
allowed-tools: Bash, Read, Glob, Grep, Write, Edit
---

# Fetch media

Pull media off a link and file it correctly. You do NOT hand-write yt-dlp commands or
name files yourself. The wrapper script does the format, folder, and naming; you just
pick the **kind** from what was asked for and run it.

**Read `brand.md` (your project root) first** for voice, audience, and positioning.

## When to use
A link is pasted with (or implying) one of:
- "use this **music** / this song / this track for the Reel" -> `music`
- "grab this **clip / video** as footage / b-roll" -> `video`
- "look at / study this **reel / competitor / reference**" -> `reference`

If it's ambiguous which kind, ask one quick question rather than guessing.

**Stills go elsewhere.** This skill is for links to **video / audio** (yt-dlp). For a
**still image** — a logo, a stock photo, a screenshot, a photo of a person/thing — use
the `fetch-image` skill instead.

## How to run
From the repo root:

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/ytdl.py" <kind> "<url>" [--subject "short-slug"]
```

| kind | format | lands in |
|------|--------|----------|
| `music` | MP3 (best audio) | `marketing/assets/music/` (filename tagged `ref`) |
| `video` | MP4 best <=1080p | `marketing/assets/_inbox/` (unfiled; move it) |
| `reference` | MP4 <=1080p + `.info.json` | `marketing/assets/reference-clips/` |

- Let the script name the file (dated, convention-matching). Only pass `--subject` if there's
  a clear short subject or the auto title would be junk.
- The script prints the saved absolute path. **Report that path back.**
- Works on any yt-dlp-supported site, not just YouTube.

## Music is reference-only
Audio pulled off YouTube is a copyright gray area. It lands tagged `ref` (scratch track)
and is **not cleared for publishing**. When you hand back a music download, remind whoever's
posting to clear a license before it goes into a published Reel.

## `reference` downloads feed niche-research
Reference clips come with a `.info.json` sidecar (title, uploader, views, duration). The
`niche-research` skill can Read those without re-fetching.

## Guardrails
Downloads are **prep, not publishing**. You still never post anything, and content
stays gated per `brand.md`. You only write under `marketing/` (which is
where every download lands).
