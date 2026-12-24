# Edit a full cut and make shorts

The local editor needs Python 3.10+, a browser with native video playback,
and FFmpeg 5.1+ with ffprobe, libx264 and AAC. For subtitles, install a build
with the libass subtitles filter and fonts for the languages you use. Recent
Chromium with H.264/AAC support is the tested browser. No package install,
login, API key, Claude Code or internet access is required to edit.

## Start a project

Run from the checkout or extracted package. Choose one command.

```bash
python scripts/studio.py
python scripts/studio.py interview.mp4 cutaway.mp4 --project .reel-studio/interview
python scripts/studio.py --project .reel-studio/interview
```

The first opens a reusable **Golden hour** example. The second starts with
your files in order, leaving the originals in place. The third resumes the
named project. Use `python3` or the Windows `py` launcher if appropriate.
Use quotes around paths with spaces. Relative paths resolve against the working
directory or `REEL_STUDIO_ROOT` if configured.

1. Open the printed address on the same computer. Keep it private. The
   session uses a random token and a port on 127.0.0.1. You can pass
   `--port 7357` for a fixed port. Each restart issues a new address.
2. Choose **Import media** or drop a video or audio file into the editor.
   Select a video in **Media** to append it, or select an audio file to use
   it as music. These imports create project copies. For large sources,
   passing the original file paths at startup saves disk space.
3. Click or drag across the filmstrip to seek. The ruler shows minutes and
   seconds. The monitor clock adds frames, so 01:05:12 is 65.4 seconds.
   Drag the edge of a clip or enter **In** and **Out** in the inspector in
   source seconds. **Out** is exclusive. Adjust speed, color, framing or
   mute. **Fill** crops the frame. **Blur background** keeps the entire shot.
4. Split a clip and remove the unwanted section. Use the arrow buttons on
   the timeline to move the selected clip earlier or later. Zoom to work on
   short passages inside a long recording. Undo and redo cover the last 100
   edit operations in the current tab.
5. Choose a canvas size in **Preview**. Turn on the dashed guide to check
   edge clearance. The guide is a general aid. Check each platform's UI.
   The live monitor uses native decoding and approximate color, caption
   layout and audio sync. Use **Export → Draft** to check the exact mix,
   cue placement and crop. The speaker button mutes monitoring only.

## Find a line and save a short

In **Captions**, add text at the current playhead or import a plain UTF-8
SRT file with numbered cues. The file should match the full cut. To generate
one from speech, make a draft before adding music and use the optional
[local transcription workflow](../scripts/README.md#pauses-and-captions).
Fix any misspellings and cue times before delivery.

Import adds cues in one undoable step. Search for a phrase, click its time,
then step to the intended start. Press **I**, seek to the first frame after
the moment and press **O**. At the last frame, **O** includes that frame.
**Create short** opens the naming panel. With no marks it starts with the
selected clip. Adjust the timeline seconds if needed, then **Save short**.
Select **Play** beside the saved name to audition the range. **Export** there
defaults to vertical 9:16. Keep the full project landscape if you like.

Changing timing or order can put other footage under a saved range. Those
shorts require review before export. Confirm only after checking the new
passage. If the out point is past the end, adjust the marks, save a new
short and remove the old one. Captions keep their absolute timeline times.
Check them after any structural change. A cue extending beyond the edit
must be corrected or removed before rendering.

| Keyboard | Action |
| --- | --- |
| Space | Play or pause |
| ← or → | Step one frame |
| Shift + ← or → | Step one second |
| Home / End | First / last frame |
| S / Delete | Split at the playhead / remove the current clip |
| I / O | Mark a range on the finished timeline |
| Ctrl or ⌘ + Z | Undo |
| Ctrl or ⌘ + Shift + Z | Redo |
| ? | Shortcut guide |

Shortcuts leave text and number fields alone. On small screens, swipe
horizontally on the toolbar for additional controls. The inspector appears
below the project panels.

## Export and reuse

Use the top **Export** button to choose the whole timeline, the current marks
or a saved short. Select one or several formats. Drafts are smaller and use
a faster encoder preset. Final outputs use H.264 at 30 fps, with 48 kHz AAC
when sound exists. See the [size table and CLI](../scripts/README.md#plan-reference).
The editor supports one primary sequence with hard cuts, a looping music bed
with level control, and caption burn-in. For dissolves, wipes, picture-in-picture
and other overlays, extend an exported plan with the command-line renderer.

An export is a snapshot. You can close the dialog and keep editing while it
runs. Click the header button again for progress, cancel or results. The
monitor in the result shows the first exported format. Download individual
files to inspect the others. Choose **New export** for another version.
Completed files survive reloading, even though the dialog history is per tab.

Your project directory contains `project.json`, browser copies under
`imports/` and a fresh `exports/<id>/` folder per completed job. Keep
`plan.json`, the optional `captions.srt` file and MP4 sidecars with the
original media. Plans and sidecars include **private absolute paths**. Share
the finished MP4. To rerender, pass the path to the actual plan.

```bash
python scripts/render.py --plan path/to/plan.json --quality final --aspect 9:16,4:5 -o release.mp4
```

To extract another passage, add `--range-frames 300:450` for seconds 10 to
15. Remove `range_frames` from a **copy** of a short plan to render all clips.
A saved editor project and a renderer plan have different schemas. Existing
0.2 plans still work with the CLI. Open their source videos or the finished
MP4 to start a visual project. The editor does not import arbitrary CLI graphs.

## Storage and recovery

- Wait for **Saved** before closing the tab. Use Ctrl+C in the terminal to stop
  the server after renders finish. Only one server owns a project. When another
  tab saves first, the older tab reports **Conflict**. Export any work you need
  from the older tab before reloading to use the newer state.
- Without an explicit project directory, the example uses `.reel-studio/demo`.
  File arguments use a directory keyed by their ordered paths. To start fresh
  choose a new directory. Reopening an existing project with different video
  arguments is rejected.
- Keep local copies of source footage and back up the entire project directory.
  Restore moved files at their original paths. Keep the session on loopback.
  Never point the editor at an untrusted project or expose the port publicly.
- Black screen or unsupported codec in the browser? Check a draft, or make a
  separate H.264/AAC editing copy. For unusually long inputs, the waveform
  can take time to appear. Playback and final rendering use the audio itself.
- The service accepts up to 64 GiB per upload and 2 MiB per JSON request.
  The project validator limits edits to 256 clips, 10,000 cues and 1,000 saved
  shorts. SRT imports are limited to 1.5 MB. Resource use depends on resolution
  and codec. Split demanding projects into chapters and export one size at a time.
- The two 640×640 harbor animations and ten-second instrumental in
  [the demo folder](../scripts/studio/demo/) were created for this repository.
  They contain no client footage. The sample illustrates crop, color, cuts
  and music. It contains no speech.
