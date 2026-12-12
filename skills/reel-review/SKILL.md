---
name: reel-review
description: >-
  Watch a RENDERED reel and critique it against the MVES rubric, then drive a
  re-cut. Runs after reel-editing or reel-render has produced an export. Uses Gemini native-video
  (the whole mp4, with audio + motion) or a local frame-extraction fallback, and
  writes a timestamped review.md. Use when a reel is exported and you want to know
  what to fix before it posts.
allowed-tools: Read, Glob, Grep, Write, Edit, Bash
---

# Reel review (the closing feedback loop)

Review the finished video before posting, starting with how the first four seconds
illustrate the hook. Read `brand.md` in the project root for voice, audience and positioning.

## Getting the render

- For a local edit, use the MP4 produced by `reel-render` or `scripts/render.py`.
- For a Vyra project, call `exportProject`, poll `getExportStatus(renderId)` until
  `status: "completed"` and download the returned `downloadUrl` with Python. Keep the
  Vyra tab open during the client-side export.
- A manual editor export also works. Use the creator's actual path or the conventional
  `marketing/reels/<slug>/export.mp4`. Timeline snapshots can miss problems in the export.

## Run the review

For a local pass, run the following command. It needs only FFmpeg and Python.

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/review.py" "marketing/reels/<slug>/export.mp4" \
    --engine frames --max-edge 720
```

The command samples up to four stills per second for the first eight seconds and one per
second afterwards. **Read the frames in timestamp order**, compare them with `script.md`,
then write the critique in `review.md`. The command itself prints a frame manifest.
Omit `--max-edge` for full resolution when checking small type. For repeated passes,
`--cache-dir "marketing/reels/<slug>/_frames/cache"` keeps verified JPEGs on disk.
Keep this folder private and outside version control. Report that audio, continuous motion
and exact A/V sync need playback review.

For a local review with the creator, add `--board marketing/reels/<slug>/review.html`.
Open the HTML beside the MP4 in a current browser. Click a sample to seek, pause
to add notes, then export the Markdown file before closing. The page contains
embedded stills and references the local video. Treat both as private.

For a full audiovisual critique, use Gemini when the creator permits uploading the video
and the supplied script to Google. The CLI defaults to this engine. It needs
`GEMINI_API_KEY` and `google-genai`. If unavailable, use the local pass above.

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/review.py" "marketing/reels/<slug>/export.mp4" \
    --engine gemini --script "marketing/reels/<slug>/script.md" \
    --out "marketing/reels/<slug>/review.md"
```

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
If the reel needs another cut, update `build.md` with the proposed changes and show
the creator what would change. Re-export using the same workflow that made the first
cut, then review the new file. Keep the creator in the loop each round. They make the
final judgment and handle posting.
