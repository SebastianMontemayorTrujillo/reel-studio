---
name: reel-render
description: >-
  Open a local visual editor or render long videos and shorts from footage or an edit plan. Use for quick cuts,
  silence trimming, montages, product demos, picture-in-picture, music,
  subtitles, transitions, and batch exports for Reels, feeds and YouTube.
  Runs FFmpeg locally without Vyra, cloud uploads or an API key.
allowed-tools: Read, Glob, Grep, Write, Edit, Bash
---

# Render a local video

Read the project’s `brand.md` and existing `build.md` when present. Use the creator’s
specified sources, preserve their content cuts and keep drafts inside the configured
output directory. Use `reel-editing` for editorial choices and the decision list.
For an active Vyra project, continue there unless a local edit is requested.

Use Python 3.10+ and FFmpeg 5.1+ with ffprobe, libx264 and AAC. Caption burn-in
also needs the subtitles filter (libass). Paths in a plan resolve against the
project root (`REEL_STUDIO_ROOT` or the working directory). Check
`${CLAUDE_PLUGIN_ROOT}/scripts/README.md` for the full field reference and
`${CLAUDE_PLUGIN_ROOT}/templates/edit.example.json` for a starting point.

## Edit interactively

For hands-on editing, run `python "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py" take.mp4 --project .reel-studio/cut`
from the project root with the creator's chosen video paths. Give the creator
the printed local URL privately and keep the process running during editing.
For a demo, omit the paths and project flag. The editor stores a local timeline
and exports an editable `plan.json` with private absolute paths. Keep the original
files in place. Read `${CLAUDE_PLUGIN_ROOT}/docs/studio.md` for detailed controls.

A short uses the finished 30 fps edit clock. For example, use
`--range-frames 90:180` with the full plan to export seconds 3 through 6,
excluding frame 180. Preserve the long version. Recheck marked selections
and cues after structural edits. Use the saved plan for repeatable renders.

## Choose a cut

- **Talking head.** Preserve all speech by default. For requested dead-space removal,
  inspect the automatic keep ranges first. The following command prints a reusable
  JSON plan to stdout. Save it as `marketing/reels/<slug>/edit.json` and check
  the boundaries, especially quiet words. Change the keep ranges to match the
  approved content cut. Retain them through subsequent renders.

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/render.py" take.mov --remove-silence --dry-run
```

- **Montage.** Use ordered clips and hard cuts by default. For a dissolve, use
  `--transition fade --transition-seconds 0.3`. Account for the overlap when timing
  music and subtitles. Mute unwanted clip audio, and only mix cleared music.
- **Screen recording or product demo.** Use `fit: "blur"` to keep the whole screen
  readable. Use a muted `inset` overlay for a supporting video, or `fill` for
  B-roll. The base audio continues through both. Place overlays on the edited clock.
- **Multiple platforms.** Request the needed formats in one `--aspect` list. Review
  the subject, text and UI clearance separately for every crop.

## Preview and finish

Render a small draft from the plan before adding final subtitles or a music bed.
For a single clip with no edits, a positional video path can replace `--plan`.

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/render.py" --plan marketing/reels/demo/edit.json --quality draft -o marketing/reels/demo/cut.mp4
```

Keep the creator’s trim checkpoint. For speech, run `transcribe.py` on that **edited**
draft to produce short timed cues. Select the recording language if known. Review
the words and timings, especially names and numbers. Skip captions on silent footage.

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/transcribe.py" marketing/reels/demo/cut.mp4 --language auto --srt marketing/reels/demo/cut.srt --cache-dir .reel-cache
python "${CLAUDE_PLUGIN_ROOT}/scripts/render.py" --plan marketing/reels/demo/edit.json --quality final --captions marketing/reels/demo/cut.srt --aspect 9:16,4:5 -o marketing/reels/demo/export.mp4
```

Render the final version from the same plan and original media. If timings change,
regenerate or realign the cues. Keep accepted files and use a fresh name for revisions.
Record the plan, output paths and unresolved checks in `build.md`. For each export,
use `reel-review`. For an optional local playback page with timestamped notes, run

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/review.py" marketing/reels/demo/export-9x16.mp4 --engine frames --max-edge 720 --cache-dir .reel-cache --board marketing/reels/demo/review.html
```

Report any limitations in playback checks. A frame pass cannot verify sound.
The creator reviews and publishes.
