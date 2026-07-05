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

The reviewable artifact is the EXPORTED file: Vyra keeps renders in its cloud with no export
API, so you drop the final render at marketing/reels/<slug>/export.mp4 (or pass a
path) before this runs.

Usage (run from your project root):
  python scripts/review.py "marketing/reels/<slug>/export.mp4" \
      --script "marketing/reels/<slug>/script.md" \
      --out    "marketing/reels/<slug>/review.md"

  python scripts/review.py "<export.mp4>" --engine frames    # no-setup fallback
  python scripts/review.py "<export.mp4>" --model gemini-2.5-pro

Prereqs: ffmpeg on PATH (both engines). Gemini engine also: GEMINI_API_KEY + google-genai.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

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
    m = int(seconds // 60)
    s = seconds - m * 60
    return f"{m:02d}:{s:05.2f}"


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


def run_frames(src: Path) -> str:
    """Extract stills (dense 0-8s, sparse after) into a temp dir; return an ordered manifest.

    Prints the manifest for the AGENT to Read each frame and write the critique itself.
    """
    out_dir = Path(tempfile.mkdtemp(prefix="reel-review-"))
    hook_fps, body_fps, hook_secs = 4, 1, 8

    # Pass 1: the hook window (0-8s) at 4 fps - the highest-leverage frames.
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-loglevel", "error",
         "-i", str(src), "-t", str(hook_secs), "-vf", f"fps={hook_fps}",
         "-qscale:v", "3", str(out_dir / "hook_%03d.jpg")],
        check=True,
    )
    # Pass 2: the rest of the reel at 1 fps.
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-loglevel", "error",
         "-ss", str(hook_secs), "-i", str(src), "-vf", f"fps={body_fps}",
         "-qscale:v", "3", str(out_dir / "body_%03d.jpg")],
        check=True,
    )

    frames = []  # (timestamp_seconds, path)
    for p in sorted(out_dir.glob("hook_*.jpg")):
        n = int(p.stem.split("_")[1])
        frames.append(((n - 1) / hook_fps, p))
    for p in sorted(out_dir.glob("body_*.jpg")):
        n = int(p.stem.split("_")[1])
        frames.append((hook_secs + (n - 1) / body_fps, p))
    frames.sort(key=lambda f: f[0])

    lines = [
        f"# frames - {src.name}",
        f"# {len(frames)} stills in {out_dir}",
        f"# dense {hook_fps}fps for 0-{hook_secs}s (the hook), then {body_fps}fps.",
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
    args = parser.parse_args()

    src = Path(args.video)
    if not src.is_absolute():
        src = (PROJECT_ROOT / src).resolve()
    if not src.exists():
        die(f"reel not found: {src}. Export the render from Vyra/CapCut and drop it there first.")
    if not shutil.which("ffmpeg"):
        die("ffmpeg is not on PATH.")

    script_path = None
    if args.script:
        script_path = Path(args.script)
        if not script_path.is_absolute():
            script_path = (PROJECT_ROOT / script_path).resolve()
        if not script_path.exists():
            die(f"script not found: {script_path}")

    if args.engine == "gemini":
        output = run_gemini(src, build_prompt(script_path), args.model)
    else:
        output = run_frames(src)

    print(output)
    if args.out:
        out_path = Path(args.out)
        if not out_path.is_absolute():
            out_path = (PROJECT_ROOT / out_path).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output + "\n", encoding="utf-8")
        print(f"\n# wrote {out_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
