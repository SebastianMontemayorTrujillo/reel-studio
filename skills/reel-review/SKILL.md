---
name: reel-review
description: >-
  Watch a RENDERED reel and critique it against the MVES rubric, then drive a
  re-cut. Runs after reel-editing has produced an export. Uses Gemini native-video
  (the whole mp4, with audio + motion) or a local frame-extraction fallback, and
  writes a timestamped review.md. Use when a reel is exported and you want to know
  what to fix before it posts.
allowed-tools: Read, Glob, Grep, Write, Edit, Bash
---

# Reel review (the closing feedback loop)

This is the step that used to not exist: the agent scripts and cuts well but has always been
**blind to the finished video** (see `reel-editing` step notes). This pass gives it eyes. Run it
after `reel-editing` has produced a render, BEFORE anyone posts. It catches the highest-
leverage failure (visuals fighting the hook in the first 4s) that no amount of good scripting
prevents on its own.

**Read `brand.md` (your project root) first** for voice, audience, and positioning.

## Getting the render (Vyra CAN export via its MCP)
The reviewable artifact is the finished `.mp4`. Two ways to get it:
- **Automated (preferred):** the Vyra MCP exports it. Call `exportProject` (returns a `renderId`) →
  poll `getExportStatus(renderId)` until `status: "completed"` → it returns a **`downloadUrl`** → fetch
  that URL to **`marketing/reels/<slug>/export.mp4`**. No manual Export click, no drag-and-drop.
  **Caveat: the render runs client-side, so the Vyra tab must stay OPEN during export** (no clicking
  needed — just leave it open). Your Bash is python-scoped, so download the URL with a
  small python fetch (e.g. `urllib`), not curl.
- **Fallback:** export from Vyra's UI (or CapCut) and drop the file at
  `marketing/reels/<slug>/export.mp4`.

Either way, `captureFrame` does NOT substitute for the render (it has misled us).

## Run the review
```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/review.py" "marketing/reels/<slug>/export.mp4" \
    --script "marketing/reels/<slug>/script.md" \
    --out    "marketing/reels/<slug>/review.md"
```
`--script` lets the reviewer check each visual against the word being SAID at that moment. Two engines:

- **`--engine gemini` (default) — the good one.** Uploads the whole mp4 (video + AUDIO + motion) to
  Gemini and returns a timestamped critique. It judges pacing,
  jarring cuts, and audio/visual sync a still frame cannot. Free at low volume (Gemini 2.5 Flash free
  tier). Needs `GEMINI_API_KEY` in the env and `pip install google-genai`. If either is missing the
  script says so and points you to the frames fallback — don't block, just fall back.
- **`--engine frames` — the no-setup fallback.** Extracts stills (dense 4 fps for 0-8s, the hook;
  1 fps after) into a temp dir and prints an ordered `[mm:ss] -> path` manifest. **You then `Read`
  each frame in order** (Read renders images), check it against the script line at that timestamp,
  and write `review.md` yourself against the rubric below. No key, no dep beyond ffmpeg.

## The rubric (grade in this order — pacing > b-roll > captions > effects)
The `gemini` engine already grades against this (it's baked into `review.py`). For the `frames`
engine, YOU grade against it:

1. **First 4 seconds (highest leverage).** Is the opening frame sharp and legible (not blurry/dark/
   ambiguous)? Do the 0-4s visuals directly **illustrate the spoken hook**, or is it a random montage
   the scroller can't parse in a glance? **Is the FACE on screen and at least partly visible in the
   first ~3s, and NOT covered by text/a card?** (A face-less opener, or one hidden behind text, makes
   scrollers bail; b-roll overlay is fine as long as the face still reads.) Fixing this moves hold-rate most.
2. **Cognitive load / one idea at a time.** Is any dense visual (a multi-row chart, a list, a
   comparison) introduced faster than a fast scroller can parse in a glance? Does the VO **verbalize the
   navigation** (chart up, VO says "we're going with number one, Men's Lust"), and does the named row
   reveal/highlight on the word? Flag any dense card that races the VO or dumps everything at once with
   no spoken pointer.
3. **Visual/word contradiction.** Any b-roll that fights the VO — the classic "a Tinder shot on screen
   while the VO says *reels*." Flag every contradicting shot.
4. **B-roll ↔ word sync.** Each clip lands ON its word/beat, not before/after. No clip that adds
   nothing (cut it). No reused clips.
5. **Captions.** Do they ADD (emphasize the punchline word, tease what's next) or just transcribe?
   2-3 words, single line, always legible (topmost, never buried behind b-roll), primary keyword in
   the first frame. Opening hook text sits at the TOP over the face, not covering it; no caption or card
   fully covers the face in the first ~3s.
6. **Pacing / dead space.** Any drag or dead air; first ~5s tight; back half not pure talking-head.
7. **Music / CTA / voice.** Music supports, never buries the VO (gentle lift, no loud tail). CTA legible.
   Follow the voice and positioning guardrails in `brand.md`. **ZERO em/en dashes** in any copy you write.

## Output: `review.md`
Write `marketing/reels/<slug>/review.md` (parallel to `build.md`):
- **Verdict:** POST AS-IS / RE-CUT NEEDED + the single biggest issue.
- **Timestamped notes:** prioritized `[mm:ss] <what's wrong> -> <fix>`, each tagged with its rubric #.
- **Re-cut list:** the concrete, ordered `build.md` changes (only if RE-CUT NEEDED).

## Incorporating external human feedback (the durable loop)
When a human critiques a finished reel — the creator, or an outside expert (this rubric's face-in-3s,
top-of-frame hook text, and one-idea-at-a-time criteria all came from an external creator review of a
reel) — do NOT let the lesson die in one `review.md`. Propagate it so it improves every
future reel, not just this one. Four steps:
1. **Distill** the review into 2 to 5 GENERAL, durable rules (drop the reel-specific nits).
2. **Anchor** them as a dated "apply as DEFAULTS" block in your `brand.md` (or a notes file it points to) —
   the canonical file every reel skill reads first.
3. **Harden the rubric** for anything a reviewer should have caught: edit the criterion in BOTH this
   `SKILL.md` AND `${CLAUDE_PLUGIN_ROOT}/scripts/review.py` (the `RUBRIC` constant) — they MUST stay word-for-word
   identical or the two engines drift.
4. **Propagate to the owning skill** so the rule fires at AUTHORING time, not just review: script rules
   to `reel-scripting`, edit rules to `reel-editing`.

## Close the loop
If RE-CUT NEEDED: hand the re-cut list back to `reel-editing` → amend `build.md` → re-assemble in the
open Vyra project → **re-export via `exportProject`/`getExportStatus`** → re-review. Repeat until the
verdict is POST AS-IS. Because the render is now MCP-exportable, a full round (edit → export → review →
re-cut) can run agent-driven while the Vyra tab just stays open — but **gate it round-by-
round, not unattended**: Vyra edits are error-prone (timeouts, track corruption) and some fixes need
assets that don't exist (a gym clip, a CTA card), so surface each round for a glance. **Final visual
judgment and posting stay with the creator** — you produce the critique and the re-cut, the creator
approves and posts (never auto-post; that's policy).
