# Reel Studio product and performance plan

The creator should be able to finish a long cut, find three memorable moments
and ship each in the right format without duplicating the project. Optimize
the time between an editorial decision and a usable result. Preserve timing,
sound and recoverability at every step.

- [Design and acceptance criteria](../docs/superpowers/specs/2026-12-12-studio-design.md)
- [Delivery sequence, module boundaries and research](../docs/superpowers/plans/2026-12-12-studio.md)
- [Editor guide](../docs/studio.md)
- [Release checklist](todo.md)

## What changed in 0.3

| Friction | Delivered behavior | Evidence |
| --- | --- | --- |
| Every revision needed another command | Local filmstrip, monitor, trim handles, frame stepping, clip controls and undo | [Browser workflow](../tests/studio_browser.py) and [model tests](../tests/model.test.mjs) |
| Hard to find a line in a long recording | Import a timed transcript, filter words, jump to a cue, mark a named short | One-hour check below |
| Vertical versions lost the context of the full edit | Named ranges use the same edited clock as the full cut. Structural changes flag them for review. | Browser test reopens a saved short, edits, undoes and verifies the exported range |
| A short kept very little footage but decoded almost everything | Seek into bounded video windows for eligible sources, preserving the original audio clock | [Sparse tests](../tests/test_sparse.py) and forced benchmark |
| A plausible-looking clip could hide a frame or caption error | Check decoded content, audio samples, individual subtitle boundaries and stream metadata | [Range](../tests/test_ranges.py) and [job](../tests/test_studio_jobs.py) tests |
| Renders blocked the creator | Snapshot a job, show progress, allow cancellation, continue editing, retain completed files | Job tests and browser playback of a finished export |
| A second tab could erase work | Versioned compare-and-save, atomic file replacement, project lock | [Server tests](../tests/test_studio.py) and two-tab browser check |

## Measured results

The same Python 3.12.14 process launcher ran both versions on Linux with a
four-CPU quota, FFmpeg 7.1.5 and local storage. The baseline consists of the
four unmodified renderer modules at `c59149f`. The candidate includes the final
rate checks at `4874577`. Both read the same synthetic 180-second 1920×1080,
30 fps H.264 MP4 with 48 kHz AAC. The source occupied 140,169,129 bytes.

The [comparison script](../tests/benchmark_render.py) includes process launch,
plan validation, input hashing, probing, transcoding, stream verification and
publication in wall time. It alternates baseline and candidate order. Every
fresh run has `--force`. The operating system may cache file pages. The separate
reuse column measures three subsequent invocations of the candidate without
`--force`, each requiring a verified cache hit. All outputs were 540×960 drafts.

| Saved keep ranges in seconds | Old median | New median | Ratio | Verified reuse median |
| --- | ---: | ---: | ---: | ---: |
| 157.1–160.1 | 12.6321 s | 0.8945 s | 14.12× | 0.1386 s |
| 10.1–11.1, 86.7–88.2, 165.1–167.1 | 12.0569 s | 1.8975 s | 6.35× | 0.1362 s |

| Workload | Three old runs, seconds | Three new runs, seconds | Frames | Scheduled samples per channel | Bytes |
| --- | --- | --- | ---: | ---: | ---: |
| Late | 12.4180, 12.7412, 12.6321 | 0.8354, 0.8998, 0.8945 | 90 | 144,000 | 890,863 |
| Separated | 11.9176, 12.4006, 12.0569 | 1.9249, 1.8975, 1.8892 | 135 | 216,000 | 1,327,518 |

All six fresh files for each case shared the same SHA-256. The late result was
`4647ed4e81065900363294c7700551f0de28c4c50fff1f8de56171c517d99053`.
The separated result was
`a4148dc6da50ccb2645d4cda0742a4ae2082ab8e24204e761a4304c86d0ee590`.
Different inputs, builds and encoders will produce different hashes. These
numbers cover sparse saved cuts. An ordinary positional trim already used
input seeking. Full transcodes, effects-heavy edits, network drives and
hardware encoders have different cost profiles.

### Repeat the comparison

From a Git clone with the merged parent available, use a temporary folder and
a local constant-rate recording at least 168 seconds long. The example
generates a comparable synthetic input. The test footage used for the
measurements is excluded from the repository.

```bash
bench=$(mktemp -d)
git archive c59149f scripts | tar -x -C "$bench"
ffmpeg -v error -f lavfi -i testsrc2=size=1920x1080:rate=30:duration=180 -f lavfi -i sine=frequency=440:sample_rate=48000:duration=180 -c:v libx264 -preset veryfast -crf 24 -c:a aac "$bench/input.mp4"
python tests/benchmark_render.py "$bench/scripts/render.py" "$bench/input.mp4"
```

The harness creates temporary outputs and stops on a byte mismatch. For a new
codec or changed muxer, inspect decoded YUV and PCM before assigning a cause.
Use a quiet machine for timing. Repeat after any change to the decoder budget,
preroll, MP4 timescale or cache identity. Keep the baseline fixed while
investigating a regression.

### One-hour editing check

A synthetic silent recording made by stream-copying the five-second 640×640
sample 720 times contained 108,000 frames. A fresh browser session imported
3,600 one-second SRT cues. Searching for **Chapter 3596** made the last
passage reachable without playing through the hour. One automated Chromium
run measured 0.42 seconds from selecting the SRT to the first page of cues,
0.25 seconds from selecting the result to a ready monitor and 1.47 seconds
from starting export to the first rendered video in the dialog. The output
from 59:56 to 59:59 contained exactly 90 frames at 540×960. The ruler needed
11 labels at maximum zoom. These are single observations on looped material.
Real event footage, speech, HDR, camera codecs and storage need separate runs.

To repeat, generate a disposable test file and open it in a new project.

```bash
ffmpeg -stream_loop 719 -i scripts/studio/demo/dawn.mp4 -c copy -movflags +faststart "$bench/hour.mp4"
python scripts/studio.py --project "$bench/long" "$bench/hour.mp4"
```

Import one numbered SRT cue per second, with the cue text equal to
`Chapter <zero-based second>`. Select the time beside the result, press **I**,
step forward three seconds with Shift + →, press **O** and save. Select the
vertical draft option for that short. Inspect frame count with ffprobe.

## Why the renderer takes different paths

1. Probe once per unique source per job. Keep original source time separate
   from edited frames. Each 30 fps edited frame schedules 1,600 audio samples.
2. For plain cuts, intersect the half-open selection with each kept span.
   Drop nonintersecting pictures. Preserve silence even if the only spoken
   shot is outside the selection.
3. For eligible constant-rate streams, take the largest gaps of at least eight
   seconds. Start on a whole second relative to the original source trim and
   retain at least half a second of preroll where available. The final filters
   choose exact frames. Share the resulting decoded picture across aspect ratios.
4. Reserve at most seven extra FFmpeg inputs per job. AAC noise synthesis may
   differ after a seek, even when timestamps match. Keep a continuous audio
   decoder through the needed section. Charge it against the same input budget.
5. Missing, conflicting or very low rate metadata disables the optimization.
   The video stream must report consistent nominal rate, average rate, frame
   count and duration. A recording with misleading metadata can still contain
   irregular timestamps. Preview important cuts from variable-rate sources.
6. For hard cuts with captions, restore the absolute frame number for libass.
   For a music bed alone, retain the full loop position and fade envelope
   while seeking the picture. Compare original pixels and PCM at boundaries.
7. When mixing voice with a music bed, preserve the limiter's history.
   Transitions, non-unit speeds, overlays and mixed audio use a final composite
   trim. This path can still process a long prefix.
8. Verify timing, streams, output sizes and hashes. Keep incomplete exports
   out of the results list. A browser export gets a fresh folder each time.
   Verified reuse applies to repeated CLI commands targeting the same output.

## Prioritized work after 0.3

The following work is proposed. Each stage has a measurable exit check.
Start with real creator projects where permission is available. Keep benchmark
fixtures synthetic and shareable. Record the source profile, FFmpeg build,
machine, memory and storage for every comparison.

### 1. Sustained editing on camera and phone media

- Build a fixture matrix covering H.264, HEVC, AV1, rotated phone clips,
  screen captures with held frames, 23.976 and 59.94 fps, delayed audio,
  long GOPs and footage carrying non-square pixel metadata.
- Measure time to first picture, cold and warm seeks to ten fixed locations,
  dropped pictures while scrubbing, process count, peak memory and disk use.
  Separate browser decode, server response and final encoding measurements.
- Offer optional 540p proxies when native playback fails or seek latency is
  high. Anchor proxy frames to the same presentation-time mapping as the
  original. Cache by original identity, proxy settings and tool version.
  Keep exports tied to original files. Add a disk budget and eviction policy.
- **Exit check** — A changed original invalidates its proxy, deleting previews
  leaves the edit intact and an original-versus-proxy cut comparison passes at
  every fixture boundary. Report median and 95th-percentile seek latency.

### 2. Dialogue editing and highlights

- Start with the existing transcription cache and silence analysis. Present
  candidate pause removals as inspectable ranges with adjustable padding.
  Play a short section before and after each boundary. Keep rejected gaps.
- Associate each word with its source ID and clock, then derive its position
  in a given cut. Preserve text corrections when the same recording moves.
  Define the behavior of captions and shorts across a ripple edit before
  offering text deletion as a video-edit command.
- Add an opt-in suggestion list derived from a transcript, speaker turns and
  complete sentences. Expose the proposed in/out points and surrounding
  context. Keep creator approval for every included selection.
- **Exit check** — A bilingual fixture with filler words, silence, repeated
  takes and two voices retains the approved words. Undo restores source
  positions, accepted text, marks and music timing in one operation.

### 3. Faster mixed audio and exports

- Measure the mixed-voice fallback separately. Compare a picture-only seek
  plus continuous audio graph with the current full composition. Preserve
  compressor and limiter state, sample offsets, music loops and fades.
- For large projects, group adjacent compatible clips from the same original
  into shared inputs. Compare against a continuous decode for both dense and
  sparse edits. Never reuse an unbounded split graph on parallel branches
  that can retain an entire movie in memory.
- Add a batch action for several saved shorts. Start with serial scheduling,
  immutable job manifests and cancellation between clips. Deduplicate common
  probes and source hashes only after verifying invalidation across edits.
- **Exit check** — Run five shorts from a 60-minute interview with speech,
  background music and subtitles. Compare raw audio and picture boundaries.
  Report total wall time, peak memory and storage alongside each output's
  frame count. A canceled set must leave earlier verified exports usable.

### 4. Composition and publication controls

- Surface the existing CLI transition and overlay model in the editor.
  Display overlap duration and reject impossible transitions before render.
  Compare preview and output at the first, middle and last overlap frames.
- Add aspect-specific framing overrides. Keep a shared editorial cut and let
  the creator correct a portrait crop independently of the widescreen master.
  Add crop keyframes only after interpolation and tracking tests pass.
- Add per-clip level, fades and optional loudness measurement. Check the
  current mix before suggesting adjustments. Evaluate both headphones and
  phone speakers using a spoken fixture and a music-heavy fixture.
- **Exit check** — One source edit yields four approved compositions. Every
  critical title and subject remains visible. Audio stays aligned at joins
  and meets the creator's chosen loudness and peak targets.

### 5. Recovery, portability and release discipline

- Add a relink flow for moved originals with identity and duration checks.
  Store a recoverable previous revision and explain conflicts before a merge.
  Offer a portable bundle with relative paths and explicit media inclusion.
- Test cancellation, restart, disk exhaustion, missing codecs and interrupted
  saves on Windows and macOS as well as Linux. Verify that keyboard editing,
  zoom, focus order and status messages work with assistive technology.
- Add opt-in hardware encoders only after capability checks. Compare quality,
  latency and size on the same material. Keep a deterministic software path.
- **Exit check** — Move a project to another machine, restore its selected
  sources, export the same timeline and compare timing and decoded content.
  Validate plugin packaging and repeat the browser workflow from the archive.
  Document any remaining platform-specific differences with the release.
