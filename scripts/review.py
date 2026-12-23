"""Watch a RENDERED reel and critique it against the MVES rubric.

The reel-producer agent scripts and cuts well but has always been BLIND to the finished video.
This is the pass that gives it eyes: feed the exported .mp4 back in, get a timestamped critique
keyed to our editing SOP (pacing > b-roll > captions > effects), then drive a re-cut.

Two engines behind one CLI (mirrors ytdl.py / transcribe.py / silences.py — deterministic
"hands" the reel-producer agent runs):

  gemini  (default) - upload the whole mp4 (video + AUDIO + motion) to Google Gemini and get a
                      timestamped critique back. This is the high-fidelity engine: it can judge
                      pacing, jarring cuts, and audio/visual sync a still frame can't. Free at
                      our volume (Gemini 2.5 Flash free tier). Needs GEMINI_API_KEY in the env
                      and `pip install google-genai`.
  frames            - no API key, no dep beyond ffmpeg. Extract stills (DENSE in the first 8s,
                      sparse after) into a temp dir and print an ordered timestamped manifest.
                      The AGENT then Reads those images and writes the critique itself.

Pass the actual local render from render.py, the Vyra MCP export download, or an
editor export. The conventional path is marketing/reels/<slug>/export.mp4.

Usage (run from your project root):
  python scripts/review.py "marketing/reels/<slug>/export.mp4" \
      --script "marketing/reels/<slug>/script.md" \
      --out    "marketing/reels/<slug>/review.md"

  python scripts/review.py "<export.mp4>" --engine frames    # no-setup fallback
  python scripts/review.py "<export.mp4>" --model gemini-2.5-pro

Prereqs: ffmpeg on PATH (both engines). Gemini engine also: GEMINI_API_KEY + google-genai.
"""

import argparse
import base64
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

from frame_sampler import add_frame_options, sample_frames

# Output/anchor root: $REEL_STUDIO_ROOT if set, else the current working directory (your project).
PROJECT_ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()

# The grading rubric. Mirrors the reel-editing MVES SOP and the specific failure modes real
# review has caught (visuals fighting the hook, a contradicting b-roll shot, transcription-only
# captions). Priority order is the SOP's: pacing > b-roll > captions > effects.
RUBRIC = """\
You are a ruthless short-form editor reviewing a finished vertical (9:16) Instagram/TikTok Reel.
Judge the RENDERED video, not the idea. Be specific and honest. Every note MUST carry an exact
timestamp (or range). Rank notes by leverage, highest first. The editing priority order is
PACING > B-ROLL > CAPTIONS > EFFECTS. If a script/brand spine is provided below, use its target
viewer and positioning; otherwise assume a fast phone-scroller.

Grade against these, in order:

1. FIRST 4 SECONDS (highest leverage). Is the opening frame sharp and legible (not blurry/dark/
   ambiguous)? Do the visuals in 0-4s directly ILLUSTRATE the spoken hook, or is it a random
   montage the viewer can't parse in one glance? If it's a talking-head, is the speaker's FACE on
   screen and at least partly visible in the first ~3s, and NOT covered by text/a card? (A
   face-less opener, or one hidden behind text, makes scrollers bail; b-roll overlay is fine as
   long as the face still reads.) Most important check.
2. COGNITIVE LOAD / ONE IDEA AT A TIME. Is any dense visual (a multi-row chart, a list, a
   comparison) introduced faster than a fast scroller can parse in one glance? Does the VO
   VERBALIZE the navigation, and does the named item reveal/highlight on the word? Flag any dense
   card that races the VO or dumps everything at once with no spoken pointer.
3. VISUAL/WORD CONTRADICTION. Does any b-roll fight the voiceover? (Classic failure: one brand's
   logo on screen while the VO names a different thing.) Flag every shot that contradicts the words.
4. B-ROLL <-> WORD SYNC. Does each b-roll clip land ON the word/beat it illustrates, not before/
   after? Any clip that adds nothing (should be cut)? Any clip reused (no repeats allowed)?
5. CAPTIONS. Do they ADD something (emphasize the punchline word, tease what's coming) or just
   transcribe the audio? Are they 2-3 words on a single line, always legible (topmost, not buried
   behind b-roll), with the primary keyword in the first frame? Opening hook text sits at the TOP,
   not covering the face; no caption or card fully covers the face in the first ~3s.
6. PACING / DEAD SPACE. Any drag or dead air? Is the first ~5s tight? Does the back half go pure
   talking-head (it shouldn't)?
7. MUSIC / CTA / VOICE. Music supports and never buries the VO (gentle lift, no loud tail). CTA
   legible if present. Voice/positioning matches the brand notes and makes no claim the brand
   hasn't cleared.

Output format (markdown):
- A one-line verdict: POST AS-IS / RE-CUT NEEDED, with the single biggest issue.
- "## Timestamped notes" - a prioritized list. Each: `[mm:ss] <what's wrong> -> <the fix>`,
  tagged with the rubric number it maps to.
- "## Re-cut list" - the concrete, ordered changes to make in build.md (only if RE-CUT NEEDED).
Keep it tight. No praise padding; lead with what to fix.
"""


def die(msg: str, code: int = 1) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def mmss(seconds: float) -> str:
    minutes, ticks = divmod(round(seconds * 100), 6000)
    return f"{minutes:02d}:{ticks / 100:05.2f}"


def build_prompt(script_path: "Path | None") -> str:
    prompt = RUBRIC
    if script_path is not None:
        prompt += (
            "\n\n---\nThe reel's spoken/planning spine (words in order, so you can check the "
            "visuals against what is being SAID at each moment):\n\n"
            + script_path.read_text(encoding="utf-8")
        )
    return prompt


def run_gemini(src: Path, prompt: str, model: str) -> str:
    """Upload the mp4 to Gemini and return the critique text."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        die("GEMINI_API_KEY is not set. Get a free key at https://aistudio.google.com/apikey "
            "and `setx GEMINI_API_KEY <key>` (reopen the shell), or rerun with --engine frames.")
    try:
        from google import genai  # noqa: WPS433 (lazy import so --engine frames needs no dep)
    except ImportError:
        die("google-genai is not installed. Run `pip install google-genai`, or rerun with "
            "--engine frames (no dependency, no key).")

    client = genai.Client(api_key=api_key)
    print(f"# uploading {src.name} to Gemini ({model})...", file=sys.stderr)
    uploaded = client.files.upload(file=str(src))

    # Video files enter PROCESSING; wait for ACTIVE before we can reference them.
    waited = 0
    while getattr(uploaded.state, "name", str(uploaded.state)) == "PROCESSING":
        if waited >= 300:
            die("Gemini took too long to process the video (>5 min). Try again or --engine frames.")
        time.sleep(3)
        waited += 3
        uploaded = client.files.get(name=uploaded.name)
    if getattr(uploaded.state, "name", str(uploaded.state)) == "FAILED":
        die("Gemini failed to process the video. Check the file, or rerun with --engine frames.")

    print("# analyzing...", file=sys.stderr)
    resp = client.models.generate_content(model=model, contents=[uploaded, prompt])
    return resp.text or "(Gemini returned no text.)"


def write_board(dest, src, frames):
    """Portable thumbnails and local playback. No server or network requests."""
    try:
        video = quote(Path(os.path.relpath(src, dest.parent)).as_posix())
    except ValueError:  # Windows paths on different drives
        video = src.as_uri()
    data = {
        "name": src.name, "url": video,
        "stills": [[ts, base64.b64encode(p.read_bytes()).decode("ascii")] for ts, p in frames],
    }
    template = Path(__file__).with_name("review_board.html").read_text(encoding="utf-8")
    # Prevent filenames containing HTML from breaking out of the script element.
    payload = json.dumps(data).replace("<", r"\u003c")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        page = Path(tmp) / "board.html"
        page.write_text(template.replace("/*REEL_DATA*/", payload), encoding="utf-8")
        page.replace(dest)
    print(f"# review board: {dest}", file=sys.stderr)


def run_frames(src: Path, *, max_edge=None, cache_dir=None, board=None) -> str:
    """Sample the opening and body in one decode. Keep the returned JPEGs for review."""
    out_dir = None if cache_dir else Path(tempfile.mkdtemp(prefix="reel-review-"))
    try:
        frames = sample_frames(src, out_dir, max_edge=max_edge, cache_dir=cache_dir)
        if board:
            write_board(board, src, frames)
    except (ValueError, OSError):
        if out_dir:
            shutil.rmtree(out_dir, ignore_errors=True)
        raise
    out_dir = frames[0][1].parent
    lines = [
        f"# frames - {src.name}",
        f"# {len(frames)} stills in {out_dir}",
        "# dense 4fps for 0-8s (the hook), then 1fps.",
        "# Read each frame IN ORDER, check the visual against the script line at that timestamp,",
        "# and write the critique to review.md against the reel-review rubric.",
        "",
        "## Frames (timestamp -> path)",
    ]
    for ts, p in frames:
        flag = "  <== HOOK" if ts < 4 else ""
        lines.append(f"[{mmss(ts)}]  {p}{flag}")
    return "\n".join(lines)


def main() -> "None":
    parser = argparse.ArgumentParser(description="Review a rendered reel against the MVES rubric.")
    parser.add_argument("video", help="path to the EXPORTED reel (e.g. .../export.mp4)")
    parser.add_argument("--engine", choices=["gemini", "frames"], default="gemini",
                        help="gemini = native video critique (default); frames = extract stills "
                             "for the agent to read (no key/dep)")
    parser.add_argument("--script", help="path to the reel's script.md (checks visuals vs. words)")
    parser.add_argument("--model", default="gemini-2.5-flash",
                        help="Gemini model (default gemini-2.5-flash)")
    parser.add_argument("--out", help="also write the output to this path (e.g. .../review.md)")
    parser.add_argument("--board", help="also write an offline .html player with timestamped notes")
    add_frame_options(parser)
    args = parser.parse_args()
    if args.engine != "frames" and (args.max_edge or args.cache_dir or args.board):
        parser.error("--max-edge, --cache-dir and --board require --engine frames")

    src = Path(args.video)
    if not src.is_absolute():
        src = (PROJECT_ROOT / src).resolve()
    if not src.is_file():
        die(f"reel not found: {src}. Provide the local video or download the editor export first.")
    if not shutil.which("ffmpeg"):
        die("ffmpeg is not on PATH.")

    script_path = None
    if args.script:
        script_path = Path(args.script)
        if not script_path.is_absolute():
            script_path = (PROJECT_ROOT / script_path).resolve()
        if not script_path.exists():
            die(f"script not found: {script_path}")

    protected = [src, script_path] if script_path else [src]
    if args.out:
        out_path = (PROJECT_ROOT / args.out).resolve()
        if out_path.exists():
            if any(out_path.samefile(p) for p in protected):
                die("choose a review output separate from the video and script")
            if out_path.stat().st_nlink > 1:
                die("refusing to overwrite a shared file")
            protected.append(out_path)
    if args.engine == "gemini":
        output = run_gemini(src, build_prompt(script_path), args.model)
    else:
        board = (PROJECT_ROOT / args.board).resolve() if args.board else None
        if board and (board.suffix.lower() != ".html"
                      or (board.exists() and any(board.samefile(p) for p in protected))
                      or (args.out and board == out_path)):
            die("choose a separate .html path for the review board")
        cache_dir = PROJECT_ROOT / args.cache_dir if args.cache_dir else None
        try:
            output = run_frames(src, max_edge=args.max_edge, cache_dir=cache_dir, board=board)
        except (ValueError, OSError) as exc:
            die(str(exc))

    print(output)
    if args.out:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output + "\n", encoding="utf-8")
        print(f"\n# wrote {out_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
