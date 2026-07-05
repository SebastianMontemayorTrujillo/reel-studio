---
name: reel-animation
description: >-
  Generate a short, on-brand 9:16 animated explainer clip to fill a b-roll GAP — a
  beat where something is explained with no real footage and no image that fits.
  Renders HTML/GSAP to MP4 via Hyper Frames; the clip is imported into Vyra as
  ordinary muted b-roll. Use when reel-editing step 4 flags a gap that pacing alone
  won't carry and a picture would actually help the viewer.
allowed-tools: Read, Glob, Grep, Write, Edit, Bash
---

# Reel animation (generated explainer b-roll)

This is the **make-the-missing-b-roll** step. It runs *inside* `reel-editing` step 4 (b-roll):
when a beat has no real clip and no image that makes sense, you generate a short animation that
**literally illustrates the words being said**, then hand it back as a muted b-roll clip. It does
NOT replace Vyra and it is NOT the finisher — it produces one asset that drops into the timeline.

**Read `brand.md` (your project root) first** for voice, colors, and positioning.

Engine: **Hyper Frames** (renders HTML/CSS/GSAP compositions to deterministic MP4 via headless
Chrome + FFmpeg). Its own skills do the heavy lifting on *how* to compose and animate; this skill
fixes *the brand*, *the paths*, and *the b-roll discipline*.

## The one rule (if you remember nothing else)
**The animation must depict what's being said at that exact moment.** It fails `reel-review` rule #2
(visuals fighting the words) the instant it's decorative or generic. If you can't think of an honest
visual for the beat, DON'T generate one — flag the gap in `build.md` and let pacing carry it, exactly
like before. A wrong animation is worse than none.

## When to use vs. not
- **Use** when: the beat is a concept/number/comparison/process being explained (e.g. "the AI ranks
  everyone," "4 to 5 profiles a day," "swipe once, it learns") and no footage/image covers it.
- **Don't use** for: anything real footage or a screen-recording already covers; pure vibe beats
  (lifestyle texture wins there); or if it would be the 3rd+ animation in a row (don't let generated
  clips clump — they read as a slideshow). Animations are seasoning, not the meal.
- **Not** generative AI art. Hyper Frames draws with code (type, shapes, icons, charts, diagrams),
  not prompt-to-illustration. If a beat truly needs a drawn character, say so and stop.
- **Real logos / images = fetch them, never hand-draw them.** If a beat shows a brand mark
  (Tinder, the App Store badge, a competitor wordmark) or any real photo, use the `/fetch-image`
  skill to download the real asset, drop it in this beat's `./_assets/` folder, and reference it
  with a relative `<img src="./_assets/tinder.svg">` (see `marketing/animations/_template/index.html`).
  A relative `<img>` is a local file, so it's render-safe under rule #6. Faking a logo as a
  CSS letter-in-a-circle is the anti-pattern this replaces.

## Read first
- The reel's `script.md` + the `build.md` you're editing — the gap is flagged there. Pull the exact
  spoken line + its caption timestamp so the clip lands ON the word.
- `marketing/animations/README.md` — the folder map + the per-clip loop.
- `marketing/animations/_template/index.html` — the branded starter (brand tokens live here).
- Your `brand.md` — voice spec (applies to any on-screen text).
- The Hyper Frames skills for mechanics: start at **`/hyperframes`** (router), then
  **`/faceless-explainer`** (every visual invented — the best match for explainer beats) or
  **`/motion-graphics`** (a single stat / lockup / kinetic line). `/hyperframes-core` = the
  composition contract, `/hyperframes-animation` = motion patterns, `/hyperframes-cli` = the CLI.

## The loop (per clip)
1. **Scaffold** — copy the template, don't edit it in place:
   `cp -r marketing/animations/_template marketing/animations/<reel-slug>/<beat-slug>`
   (`<beat-slug>` = a few words of the line, e.g. `ai-ranks-everyone`).
2. **Compose** — edit the two EDIT ZONES in `<beat-slug>/index.html` to depict the beat. Set
   `data-duration` to the clip length (**1-3s** for a b-roll fill; match roughly to how long the line
   is on screen). Keep motion **subtle** — this sits behind captions, it's not the star.
3. **Render** —
   `cd marketing/animations/<reel-slug>/<beat-slug> && npx hyperframes render -o renders/<beat-slug>.mp4`
   (add `--resolution portrait` only if a composition isn't natively 1080x1920). Lint first with
   `npx hyperframes lint` if it misbehaves.
4. **Eyeball it** — extract a frame and Read it (you have image eyes):
   `ffmpeg -y -i renders/<beat-slug>.mp4 -vf "select=eq(n\,20)" -vframes 1 renders/_check.png`
   (or `npx hyperframes snapshot`). Confirm: background, accent color, fonts right, text has
   **zero em/en dashes** (see `brand.md`), content inside the safe band, and it actually illustrates the line.
5. **Hand off to `reel-editing`** — give it the mp4 path. In Vyra it's a **muted** clip on the
   **b-roll** track (NOT above captions), started ON the word, `scaleMode: fill` if needed, **used
   once**, interleaved (don't clump with other b-roll or other animations).
6. **Write `animation.md`** in the beat folder (below) so it's reproducible.

## Brand (already wired into `_template`)
1080x1920 · use the background color, accent color, and fonts from your `brand.md` (they are
pre-wired into `_template`) · **ZERO em/en dashes** in any on-screen text (periods, commas, or "to"
for ranges) · follow the Person setting and positioning guardrails in `brand.md` for any on-screen copy.

## Overlays (secondary mode)
Default is a full-frame opaque b-roll clip. For a lower-third / callout that sits *over*
the talking head, render `--format mov` (or `webm`) for an alpha channel, drop the background,
and place it on a track **above** captions in Vyra. Keep it rare — talking-head reels are face +
b-roll first.

## Output: write `animation.md`
Mirror the `build.md` discipline so any clip can be rebuilt.

```markdown
# animation.md — <beat-slug>

Reel: <reel-slug>
Fills beat: "<exact spoken line>"  (@ caption ts <mm:ss>)
Why an animation: <no footage / no image that fits; what the viewer now sees>
Source: index.html  |  Render: renders/<beat-slug>.mp4  |  Duration: <n>s
Placement in Vyra: b-roll track, muted, starts on "<word>", used once
On-screen text (verify zero em/en dashes): "<text>"
```

## Voice / review
The generated clip is graded by `reel-review` like everything else — rule #1 (first 4s visuals must
illustrate the hook) and rule #2 (no visual fighting the words) apply to it directly. If review flags
it, re-compose or cut it; a flagged animation gets pulled, not defended. Final visual judgment and
posting stay with the creator.
