# Reel Studio delivery checklist

[Design](../docs/superpowers/specs/2026-12-12-studio-design.md) · [Implementation plan](../docs/superpowers/plans/2026-12-12-studio.md)

- [x] Merge 0.2.0 and capture the performance baseline.
- [x] Confirm editor plus engine scope and close design review questions.
- [x] T01 Bounded seeking for sparse cuts.
- [x] T02 Media and project service.
- [x] T03 Precise range exports.
- [x] T04 Clip editing and history model.
- [x] T05 Validated render snapshots.
- [x] T06 Playable browser workspace.
- [x] T07 Save, resume, mark shorts and export.
- [x] T08 Verify, measure and document the release.

## Evidence

[Performance report and next stages](plan.md) · [Editor guide](../docs/studio.md)

- 68 Python tests and 13 Node tests passed on Linux with Python 3.12.14,
  FFmpeg 7.1.5 and Node 24.22.3.
- Chromium 156 tested drag trimming, playback, keyboard steps, reorder,
  SRT search, pagination, undo, reload, stale shorts, MP4 playback, byte
  downloads and conflicting saves. Checked widths from 320 to 1440 pixels.
- A local Claude Code install included the sample and editor. The installed
  copy exported two final sizes together. Both had 180 frames and 288,000
  scheduled samples per channel. Plugin validation passed. The optional
  directory check still flags a missing public privacy policy URL for the
  existing remote Vyra integration.
- No platform tests on macOS, Windows, Safari or a physical phone. The live
  preview is approximate. Verify the rendered draft before publishing.

## Repeat checks

```bash
python -m unittest discover -s tests -v
node --test tests/model.test.mjs
python tests/studio_browser.py
claude plugin validate .
git diff --check
```

The optional browser test uses Python Playwright with system Chromium or its
installed Chromium build. Browser and developer tools are unnecessary for
running the renderer. Only the visual workflow requires a browser.
