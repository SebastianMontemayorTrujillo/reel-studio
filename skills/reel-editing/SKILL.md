---
name: reel-editing
description: >-
  Cut and assemble a talking-head into a finished reel following the MVES editing
  SOP (order of operations, pacing, captions, b-roll, music), using local FFmpeg or Vyra and always writing a build.md decision-list. Use when a reel's footage
  exists (scripted or unscripted) and it's time to actually edit the video.
allowed-tools: Read, Glob, Grep, Write, Edit, Bash
---

# Reel editing (MVES)

This is the editing SOP — the *how to cut the video* step. It runs after `reel-scripting`
(which owns the words + shot list) or straight off a raw take. Editing owns the timeline. Same
order of operations every reel, no exceptions, so it's "minimum viable" instead of a guessing game.

**Read `brand.md` (your project root) first** for voice, audience, and positioning.

Adapted from creator **Mino Lee's Minimum Viable Editing Strategy (MVES)**, reconciled to how this
agent actually works:
- Continue an open **Vyra** project via its MCP. For a local edit or when Vyra is
  unavailable, use **`reel-render`** to turn these decisions into a preview and final MP4.
  Always keep a complete `build.md`.
- **During assembly you can't see the live timeline** — `captureFrame` helps but has MISLED us (see
  Captions), so prove structure over frame-grabs. But once the reel is **exported**, you DO review it:
  run the `reel-review` skill on the render (step 7) instead of leaving all visual judgment to the creator.

## Read first
- The reel's `script.md` (the spine — spoken lines in order, also the caption text). **Unscripted take?**
  Generate the spine with `python "${CLAUDE_PLUGIN_ROOT}/scripts/transcribe.py" "<clip>" --out marketing/reels/<slug>/script.md`
  (faster-whisper, timestamped). Whisper mis-hears jargon ("Claude Code"->"clock code") — skim it.
- `marketing/assets/README.md` — b-roll taxonomy + naming, so every clip you cite is a real path.
- Your `brand.md` — keyword-SEO, first-frame keyword, geotag mechanics, and the binding voice spec
  (applies to caption copy too) plus every Vyra how-to gotcha learned in production.

## The one rule (if you remember nothing else)
**Cut the dead space aggressively, on every single cut.** Pacing beats effects, sound design, and
b-roll. A tight reel with zero b-roll can go viral on pacing alone. A gorgeous reel with great
b-roll and captions still flops if it drags. Priority order: **pacing > b-roll > captions > effects.**

## The workflow that works (human/AI split)
For a talking-head, the reliable division of labor is:
1. **The creator does the CONTENT cull** — which fumbles / rambles / redundant beats to drop. Only they can
   hear that. Give them a clean, dead-space-removed talking head to cut on (strip overlays first).
2. **Agent does the MECHANICAL pass** — dead space, b-roll, captions, music, timing.
3. **Checkpoint after the trim, before overlays** — let the creator approve the cut, THEN build on top of it.
Preserve their cut BEFORE you touch it: record the kept source-spans into build.md so the content work
is never lost to a Vyra hiccup.

## The 6-step order (run in this order, always)

1. **Rough cut** — footage in order on the timeline. Trim obvious dead weight: setup, false starts,
   tangents. Cut the flub takes (someone's mic knock, an "oh shoot" restart) entirely.

2. **Kill dead space** — the #1 hack, and DON'T guess: run
   `python "${CLAUDE_PLUGIN_ROOT}/scripts/silences.py" "<clip>" --min-silence 0.3 --padding 0.08 --json` — it prints every silent gap to
   CUT and the speech spans to KEEP. Trim to the KEEP spans; cut slightly *before* each pause ends.
   Consume its output directly (do NOT hand-retype spans — that dropped "smoking addicts" once). Note
   the pass in build.md. For local renders, `render.py <clip> --remove-silence --dry-run`
   runs this analysis and emits an editable `keep` array. Reuse the saved plan.

3. **Frame / scale** — a typical b-roll library is **~97% horizontal (16:9); only a few clips are
   truly vertical.** In a 9:16 canvas, horizontal clips **MUST be `scaleMode: fill`, center-anchored
   (center-zoom)** — fill the frame, crop the sides, show the center. **NEVER letterbox/`fit`** (reads
   as "clip floating in the middle, weird") and **NEVER rotate** a horizontal clip to fake vertical.
   Give the few native-vertical clips prime spots. Keep the top/bottom dead zones (UI + caption band)
   clear. On the talking head: face centered, eyes top third. In the OPENING (~first 3s) the face
   must be on screen and readable, never covered by text or a card (see step 4).

4. **B-roll** — the rules that hold the edit together:
   - **Each clip used at MOST once. No repeats.** Reuse gets spotted instantly (brushing-teeth-9x got
     called out). ~40 clips exist — there's no excuse to camp on 7.
   - **Match the clip to the word being SAID, and sync to the ACTUAL caption/word timing** — not your
     assumed beat position (that landed the jug + brushing clips *before* their lines twice). Pull the
     caption chunk timestamps as ground truth and start the clip ON its word.
   - **INTERLEAVE b-roll and talking-head across the WHOLE reel.** Do NOT clump (wall-to-wall b-roll
     then a block of pure face reads bad). ~50-60% b-roll / 40-50% face, no stretch >7-8s of either,
     and the final stretch is NOT pure talking head. Keep the face on the payload + closer punchlines.
   - **Confessional / intimate reels: protect the face-time.** When the reel's whole move is talking
     STRAIGHT to the viewer (the intimate on-camera rig from `reel-scripting`), lean toward MORE face and
     fewer cutaways than usual. Don't bury the eye contact under b-roll. The intimacy IS the content.
   - **Opening (~first 3s): the FACE must be on screen and at least partly visible, never covered by
     TEXT or a card** (a face-less opener, or one hidden behind text, makes scrollers bail). B-roll that
     still shows the face is fine. This is a PER-REEL call, not a mandate: a face-hold opener (hold the
     face, hook text at the TOP over it) and a first-5s hyper-cut (6ish DIFFERENT clips ~0.5-1s each) are
     BOTH fine, as long as a recognizable face reads within ~3s and no text sits over it. Tight snips
     ~0.5-1.5s elsewhere; denser cuts over choppy short-segment stretches so jump cuts hide behind
     b-roll. Mute all b-roll.
   - **One idea at a time. Do NOT front-load a dense visual faster than a scroller can parse.** When a
     beat shows a chart / list / comparison, HOLD it and let the VO point to the row: reveal or highlight
     the specific item on the exact word the VO names it (highlight "number one" as they say "number one"),
     not all rows racing past the VO. The VO drives the chart, the chart never drives the VO. (A dense
     6-row chart flashed too fast for a reviewer to follow — "too high IQ for monkey brain scrolling".)
   - **Cut a clip that adds nothing** rather than forcing it. When a beat has no true match, adjacent
     lifestyle texture or tight pacing carries it — flag the real gap in build.md (gym/shower/etc.).
     - **If the gap wants a REAL still** — a brand logo (Tinder, App Store), a stock photo, a photo of
       a person/thing, or a screenshot of an article/tweet — **fetch the real one** via the `fetch-image`
       skill (`${CLAUDE_PLUGIN_ROOT}/scripts/fetch-image.py`, or `npx hyperframes capture` for screenshots, +
       `remove-background` for cutouts). It lands under `marketing/assets/` so you `importFromAllowedDir`
       it like any b-roll. Never hand-draw a logo — get the actual asset.
     - **If the gap is an EXPLAINER beat** (a concept/number/comparison being explained and a picture
       would genuinely help, but no footage/image fits), you can now **generate** one: run the
       `reel-animation` skill to render a short on-brand 9:16 animation illustrating the line, then
       place its `.mp4` here as a **muted** b-roll clip (used once, synced to the word). Only for
       honest gaps and never clumped — a wrong/decorative animation fails `reel-review` rule #2, so
       cut it rather than force it. Vibe/lifestyle gaps still get real texture or pacing, not an animation.

5. **Captions** — **2 to 3 words, SINGLE line** (not 3-4). Auto-time from the audio; primary keyword
   in the first frame; trim the tail before black. **CRITICAL z-order:** captions MUST be the
   physically TOPMOST track, above every b-roll track — they got buried behind b-roll TWICE.
   `captureFrame` is UNRELIABLE for verifying this; prove it by the **track stack structure** (report
   it top-to-bottom) and have the **creator confirm in playback**. Never declare captions fixed off a
   frame grab alone. **Vertical placement:** default chest-height center; the **opening hook text sits at
   the TOP of the frame over the face** (not centered over it), and never let a caption or card fully
   cover the face in the first ~3s. When a dense card is up, LIFT the captions off it so both read (the
   proven move: captions raised to just above the chart card).

6. **Music** — sync EARLY (before fine-cutting). Pick from `marketing/assets/music/` or fetch a track
   you paste via `fetch-media`. **Gentle lift, never a spike:** low bed under the VO (~15%),
   a smooth easeInOut swell to a modest peak (~22-24%, NOT 34%+) landing on the payload turn, back
   down for the closer, gentle fade to 0 — no loud tail, music never buries the VO. Mute b-roll audio.
   Use cleared music for the final export. Tracks labeled `ref` are for scratch edits.

7. **Review the render** — the loop-closer, and the step that used to not exist. After the reel is
   assembled, **export it** via `reel-render`, the Vyra MCP (`exportProject` → `getExportStatus.downloadUrl`
   → fetch to `marketing/reels/<slug>/export.mp4`; your Vyra tab stays open during render) or you
   drop it there manually. Then run the **`reel-review`** skill on it:
   `${CLAUDE_PLUGIN_ROOT}/scripts/review.py` grades the finished video against this
   same MVES rubric (Gemini native-video, or a local frame pass) and writes `review.md` + a re-cut list.
   The #1 thing it catches is **visuals fighting the hook in the first 4s** — the failure good scripting
   can't prevent. Feed the re-cut list back into steps 1-6, re-export, re-review, until it passes.

## Driving Vyra (assembly)
Happy path: add `marketing` as a Vyra allowed-dir + open a New Project (9:16); you
`importFromAllowedDir` the media and build. **Gotchas (all bit us):** work in SMALL batches (≤16
items) — big batches time out AND corrupt sibling tracks; **re-fetch `context` after any timeout**
before retrying (don't trust a stale "empty/done" read, don't double-add); `trimEnd` must be < the
clip's true source duration; **track IDs RENUMBER after deletes** so re-read IDs before positional
adds. The talking-head track is cheaply rebuildable from the silences.py KEEP map if clobbered.
If Vyra is unavailable, use `reel-render` when the source files are local.

## Output: write `build.md`
Keep these decisions in the active editor or local JSON plan. ALWAYS write `marketing/reels/<date-slug>/build.md` so the edit
is reproducible. Reference footage + b-roll by filename/path.

```markdown
# build.md — <reel slug>

Source talking-head: assets/talking-head/<file>.mov
Music: assets/music/<file>.mp3  |  gentle-lift envelope, b-roll audio muted
Creator content cut (master kept-spans, source s): <record BEFORE editing so the cut is never lost>

## Dead-space passes (silences.py --min-silence 0.3)
- [ ] Trimmed to KEEP spans; flub takes cut entirely
- [ ] No clip lingers past its point

## Opening (face readable within ~3s, hook text on TOP, never covered by text)
<face-hold OR hyper-cut, per-reel call; face reads by ~3s either way>
1. 0.0-0.8s | face-hold OR b-roll <path> (scaleMode fill/center) | hook caption TOP "<2-3 words>"
...

## Timeline (spoken word @ caption-time -> trim -> b-roll -> caption)
| # | word/line (caption ts) | trim | b-roll clip (scaleMode) | caption (2-3 words) | face or b-roll |
|---|------------------------|------|-------------------------|---------------------|----------------|
| 1 | HOOK ... (0.0)         | ...  | <clip>                  | "..."               | b-roll         |

## Track stack (top->bottom): captions / b-roll / talking-head / music   <- captions MUST be top
## Notes
- Each clip once (list): ...   | Interleave: ~X% b-roll / Y% face
- Opening: face reads by ~3s, hook text on TOP, not covered by text (face-hold or b-roll = NOT a
  deviation; log a deviation only if the opener is face-less by intent)
- Dense cards (chart/list): VO names the row, item highlights on its word (one idea at a time)
- Missing b-roll (gaps): gym / shower / ...  (pacing carries; shoot later)
- First-frame keyword: ...   | Music swell lands on payload @ <ts>   | Tail trimmed before black: yes
```

Hand off caption + 5-hashtag set + geotag to `marketing-content`; here just carry the first-frame
keyword + CTA.

## Voice (caption copy fails review if broken)
Follow the Person setting in `brand.md` (some brands narrate as "I", some as "we"); a personal
founder-origin piece may use "I" even for a "we"-default brand — flag it as a per-piece exception.
Common defaults (see `brand.md`): **ZERO em/en dashes** (periods, commas, or "to" for ranges), no
startup filler. Follow the positioning guardrails in `brand.md` for how to describe the product.
