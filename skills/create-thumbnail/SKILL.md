---
name: create-thumbnail
description: >-
  Make the cover image (thumbnail) for a Reel/TikTok in the creator's own style: a clean
  still of their face + one big tilted series label (e.g. "Day N") in white with a
  heavy black outline, nothing else. Grabs the face from the RAW uncaptioned talking-head
  footage (not the captioned export) so there's no subtitle to fight, renders one 1080x1920
  PNG. Delivered alongside the reel so both get uploaded. Use after a reel is cut, or when
  asked to "make the thumbnail / cover for this."
allowed-tools: Read, Glob, Grep, Write, Edit, Bash
---

# Create thumbnail (reel / TikTok cover image)

The **cover-image** step, and the last thing you hand over with a finished reel: the creator
uploads the reel + this cover together. The cover is their **own face** + one big tilted **series
label** (e.g. "Day N", the day of a posting challenge), white with a thick black outline. That's it.
This is a **personal-brand** asset, NOT polished product marketing, so it's deliberately raw and
low-production. **No brand accent color, no display serif, no hook line, no badge box, no gradient.**
Match the creator's existing covers (see their past thumbnails, or a screenshot dropped in `_ref/`).
It is a SINGLE still.

**Read `brand.md` (your project root) first** for the accent color, cover style, and series label.

Engine: **Hyper Frames** static card (same mechanism as the title cards). Frame extraction is
`${CLAUDE_PLUGIN_ROOT}/scripts/grab-frame.py` (ffmpeg, runs as `python ...`).

## The one rule (if you remember nothing else)
**Grab the face from the RAW talking-head footage, NOT the captioned export.** Finished reels
have burned-in captions the entire runtime (even the b-roll), so a still from the export always has
a subtitle in it that a thin label can't fully cover. The raw take
(`marketing/assets/talking-head/*.MOV`) is caption-free, so you get a clean face and can place the
label anywhere. Always prefer the raw source.

## Read first
- `marketing/reels/<slug>/_ref/` — if a screenshot of a past thumbnail was dropped there, **match its
  layout** (label placement, font, tilt). The reference wins over the defaults below.
- Confirm the **series label** (e.g. the day number of a posting challenge, "Day 5") if not given.
  Don't guess it. See `brand.md` for the series-label style.
- Your `brand.md` — this cover is a raw personal-brand post, so keep it raw/authentic, not polished
  product-brand.

## The loop
1. **Find the raw take.** Look in `marketing/assets/talking-head/` for the clip this reel was cut from
   (e.g. `2026-07-01_talkinghead_goal-bigger-than-self_take01.MOV`). If you're running as the last step
   of `reel-editing`, you already know which clip it was. **Only** if no raw take exists, fall back to
   the captioned `export.mp4` and read *Fallback* below.
2. **Grab candidate faces** and pick the best:
   `python "${CLAUDE_PLUGIN_ROOT}/scripts/grab-frame.py" candidates "<raw-take>.MOV" --n 8 --max-edge 720`
   (writes JPEGs next to the clip in `_frames/`, or pass `-o <dir>`). **Read the candidates** — you have
   image eyes — and choose the most expressive, in-focus face: eyes open, engaged, mid-word or looking
   just off-camera reads great; skip blinks, blur, tongue-out, and looking-straight-down frames.
   For repeated passes, add `--cache-dir "marketing/reels/<slug>/_frames/cache"` to reuse verified
   JPEGs. This stores private stills locally. Keep the cache out of version control.
   Very short takes may yield fewer than eight distinct frames.
3. **Extract it full-res** using the exact seconds printed for the candidate. The filename
   rounds to whole seconds. Put the image in the cover card's assets.
   `python "${CLAUDE_PLUGIN_ROOT}/scripts/grab-frame.py" at "<raw-take>.MOV" <ts> -o marketing/animations/<slug>/cover/_assets/face.png`
   (the folder is created for you).
4. **Scaffold the card** (copy, don't edit the template in place):
   `cp -r marketing/animations/_template marketing/animations/<slug>/cover` (keep the `_assets/face.png`
   from step 3). You will REPLACE `cover/index.html` with the layout below — the template is just for
   the folder wiring (`hyperframes.json` etc.).
5. **Write `cover/index.html`** — see *The layout*. Full-bleed face + one tilted series label. It's a still:
   `data-duration="0.1"`, empty timeline, no motion.
6. **Render one frame -> PNG:**
   `cd marketing/animations/<slug>/cover && npx hyperframes snapshot . --at 0 --describe false -o renders`
   (writes `renders/frame-00-at-0.0s.png`; `--describe false` skips the Gemini vision call).
7. **Eyeball it** — Read the PNG. Confirm: face reads at small (grid) size; the label is legible, tilted,
   white with a clean black outline; it sits over negative space / the chest, NOT across the face; it
   matches the `_ref/` style; nothing else on screen.
8. **Deliver** — copy the final to `marketing/reels/<slug>/cover.png` and say it's ready to upload
   with the reel. Add a one-line note to `build.md` (raw-take ts + label). You never post.

## The layout (default — override with the `_ref/`)
- **Face**: full-bleed `<img src="./_assets/face.png">`, `object-fit: cover`, filling 1080x1920. No
  scrim, no filter.
- **Series label**: ONE line, BIG and with presence (match the creator's past cover). `Poppins` weight 800
  (rounded heavy sans, close to a CapCut font; swap to the `_ref/` font if it differs), ~250px, **white fill +
  ~18px black `-webkit-text-stroke`** with `paint-order: stroke fill` so the stroke sits under the fill
  for a clean edge, only a slight tilt `rotate(-3deg)` (usually near-flat, not angled). Place it LOW —
  bottom third, over the chest/torso — wherever the frame has empty room. **Never across the face.** A
  soft `text-shadow` helps it lift off a busy background.
- **Center-safe**: keep the label inside the middle ~1080x1080 square so Instagram's grid crop can't
  clip it. Away from the top ~14% / bottom ~10% (platform UI).

Reference implementation (this is the whole file):
```html
<div id="day" class="clip" data-start="0" data-duration="0.1" data-track-index="2">Day 5</div>
<style>
 #day { position:absolute; left:50%; top:1440px; transform:translateX(-50%) rotate(-3deg);
   font-family:"Poppins",sans-serif; font-weight:800; font-size:250px; color:#fff;
   -webkit-text-stroke:18px #000; paint-order:stroke fill;
   text-shadow:0 6px 20px rgba(0,0,0,.45); white-space:nowrap; }
</style>
```

## Fallback: only a captioned export exists
If there's genuinely no raw take, grab from `export.mp4` but select a candidate that has BOTH a good
face AND a short caption (1-2 words), then place the label over the caption to occlude it. Long captions
will peek out the sides of a narrow label — accept it or pick a different frame. This is why the raw
take is always preferred.

## Notes
- **Personal-brand raw, not product-brand.** If a specific piece is faceless/graphic and needs a designed
  cover instead, say so and build it like a static title card — but face + label is the default for a
  daily posting challenge.
- Frame stills in `_frames/` are scratch (git-ignored under `marketing/`); only `cover.png` + the
  `build.md` note are deliverables.
- Final visual judgment and posting stay with the creator.
