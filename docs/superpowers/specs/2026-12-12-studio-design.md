# Reel Studio • A visual editor for long cuts and shorts

## Outcome

A creator with a folder of talking-head footage, a recorded demo or a finished video
can open a local editor, rearrange and trim the story, mark sections worth sharing,
and export MP4 files. The long edit remains intact. Content stays on the computer.
The same renderer powers this editor and the existing Claude Code workflows.

The creator chose a visual editor and engine improvements together. Product and
engineering details below are implementation decisions. The primary target is a
single editor working on a desktop. Narrow screens still need access to the main
controls. The release builds on commit c59149f, which added local rendering but
only allowed a browser to review a finished video.

## Approaches considered

| Direction | Benefit | Cost | Decision |
| --- | --- | --- | --- |
| Local timeline over the existing renderer | Transfer edits between human and assistant, keep MP4 verification and work offline | Two preview modes require clear labeling | Selected |
| More automated clip suggestions in the plugin | Fast for a repeatable editorial format | Creators still need another tool for precise changes | Keep as an extension |
| Replace the engine with a browser codec pipeline | Direct access to browser frames | Duplicates compositing, file and codec work, adds browser limits to final export | Retain native FFmpeg |

## The working session

1. Run `python scripts/studio.py`. Start with a compact example that plays immediately
   or pass local video paths. The app prints a private local address. No browser
   opens without a request. A named project directory lets the same command resume.
2. Bring in local media. A library presents thumbnails, names and durations.
   Source media stays read-only. The project owns any browser-imported copies.
3. Arrange clips on a time-proportional filmstrip with a time ruler and movable playhead.
   Trim edges, split, duplicate, remove or reorder clips. Adjust speed, crop position,
   fit, mute and color with an inspector. Undo and redo changes. Pan through long
   timelines at a closer zoom. A player shows the current time and selected canvas.
4. Set in and out points and save named short selections. Use an edited timeline
   clock, independent of source position. Return to a selection from a list.
   Time-changing edits must not silently move a short onto unrelated content.
5. Choose full timeline or a saved range. Pick a draft or final export, select
   one or more formats and render. Keep editing while a snapshot renders. Show
   status and provide downloads. Review the rendered MP4 for exact audio, timing,
   effects and text. Preserve the original project and all prior outputs.
6. Persist work and reopen it. Offer editable export plans for use with the plugin.
   Make failures actionable, especially unavailable codecs, stale saves, invalid
   timing, missing media and insufficient disk space.

## User interface

A compact top bar holds the project name, save state, history and primary export
action. A media bin and clip inspector flank a central monitor. Below it, transport
controls and a zoomable timeline share the full width. Selected items, edit handles,
the playhead and in/out marks need separate appearances. Use real sample footage
and working controls. No network fonts or remote media. Preserve keyboard focus,
readable contrast and accessible button names. Keep timeline and source playback
interactive without generating a full file on each change.

## Requirements and evidence

| ID | Observable behavior |
| --- | --- |
| AC-01 | Existing render, review, frame extraction, transcription and silence tests still pass. The original command line works independently. |
| AC-02 | Opening the editor creates a usable example or loads the specified material. Imports stream into a project. A user can seek inside a large file without receiving its entire body. |
| AC-03 | Clip trims, splits, deletes, duplicate and reorder update duration, preview and history consistently. Trim excludes the out frame. Undo and redo cover the edit. |
| AC-04 | Project state survives refresh and restart. An older tab cannot silently overwrite a more recent save. A failed write leaves a readable version. |
| AC-05 | A named range saves on the edited frame clock. Exporting it leaves the full cut untouched. Invalid or stale selections cannot render as if current. |
| AC-06 | A draft MP4 and a full-quality render are obtainable. A renderer error surfaces with recovery. Cancel or failure must not publish an incomplete MP4. |
| AC-07 | A late three-second selection from a three-minute CFR test recording spends materially less time decoding discarded footage. Target ≥3× median speedup with identical decoded frames for eligible inputs. Compare uncached runs. |
| AC-08 | Audio and video boundaries agree at 30 fps and 48 kHz. Verify short selections across a clip boundary and at non-unit speed against known colors, duration and audible samples. |
| AC-09 | Serve only registered files, fixed application assets and finished exports. Reject unknown identifiers and arbitrary paths. Limit inputs, bind locally, check writes, and avoid third-party uploads. |
| AC-10 | Desktop keyboard and pointer users can complete the workflow. The phone layout keeps the actions reachable. UI tests include actual export and downstream probing. |
| AC-11 | Long projects avoid per-frame DOM rebuilds, rate-limit saves and use bounded jobs. State the tested duration, resolution, time, resource constraints and fallback behavior. |
| AC-12 | Provide setup, limitations, repeatable benchmarks, project conventions and migration instructions. Validate the plugin separately from testing Python. |

## Contracts and limits

- Python 3.10+, FFmpeg/ffprobe 5.1+, standard library and browser modules. Keep
  the current renderer and its four aspect ratios, SDR H.264 at 30 fps and AAC.
  Only supported source media can play natively. The exact render uses originals.
- The editor operates on stable media IDs, never server paths sent by a browser.
  Project JSON uses integer frames for source in/out, edited selections and cues.
  Use half-open intervals. Clip duration is rounded once after applying speed.
  The runtime validates the final plan. Keep the plan adapter separate from the UI.
- Aim for no required extra runtime or service. Prefer direct input seeks on
  the proven fast path, bounded decode windows and honest fallback for complex cuts.
  Regeneration from source is always possible. Distinguish cached and fresh timings.
- Changes that affect a rendered draft must leave it labeled as a past snapshot.
  Rendered captions and music use the finished edit clock. The player provides
  an interactive approximation. Never promise frame-perfect HTML media seeking.
- The first visual workflow emphasizes a primary picture sequence, audio, captions
  and short selection. Existing command-line functionality remains available for
  compositing. Collaboration, hosted uploads, automatic publishing, arbitrary
  third-party plug-ins, multicamera sync, HDR mastering and semantic highlight
  ranking require their own validation and are outside this release.
- Project storage stays local. A project is not a security boundary for people
  who already have write access to its directory. Do not expose this service
  on a public interface or modify a user's source files in place.

## Checks before delivery

Run all Python tests, browser model tests, a real browser session with media,
full and range FFmpeg renders, metadata and decoded-output checks, a controlled
benchmark, and a clean Git diff review. Report supported operations and known
limitations. Keep project output and test fixtures outside the source tree,
apart from the small original sample used by the editor.

## Decisions after the design review

1. AC-07 compares the same saved `keep` plan against the merged renderer at
   c59149f. A direct positional trim is a useful control, not the baseline.
2. Shorts preserve the phase of the edited soundtrack and the section of the
   music envelope at the selection. A new fade belongs to a separate edit.
   Preserve captions and overlays across the boundary by trimming the composite
   on the exact path. A fast path is acceptable only where timing is equivalent.
3. The visual release includes one local music bed with level adjustment,
   timed text entry and correction, plus a reusable list of named shorts.
   Keep full script transcription available through the existing local command.
   Expose the same cut plan to the plugin. Render a draft to check the mix.
4. Short selections use the original edited clock. After structure changes, flag
   them for explicit review or remove with an undoable action. Never silently
   publish a different passage. Reject out-of-bounds cues until corrected.
5. The creator delegated the remaining design and execution details. Work on a
   separate branch. Land this new scope in a reviewable pull request.
