"""End-to-end local frame extraction. No accounts, network or optional Python packages."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class FrameTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.src = self.root / "sample clip.mp4"
        self.make_video()

    def make_video(self, rate=12, duration=10):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi",
                        "-i", f"testsrc2=s=160x90:r={rate}:d={duration}", "-an",
                        "-c:v", "mpeg4", str(self.src)], check=True)

    def cli(self, script, *args, success=True):
        env = dict(os.environ, REEL_STUDIO_ROOT=str(self.root), TMPDIR=str(self.root),
                   TEMP=str(self.root), TMP=str(self.root))
        result = subprocess.run([sys.executable, str(SCRIPTS / script), *args],
                                capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result

    def review(self, *args, success=True):
        return self.cli("review.py", self.src.name, "--engine", "frames", *args, success=success)

    def dimensions(self, path):
        return subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height", "-of", "csv=p=0:s=x", str(path)], text=True).strip()

    def test_review_samples_actual_hook_and_body_frames(self):
        manifest = self.review("--max-edge", "80").stdout
        stills = re.findall(r"^\[([\d:.]+)\]  (.*?\.jpg)", manifest, re.MULTILINE)
        self.assertEqual(len(stills), 34)
        self.assertEqual([stamp for stamp, _ in stills[-3:]], ["00:07.75", "00:08.00", "00:09.00"])
        self.assertEqual(manifest.count("<== HOOK"), 16)
        self.assertTrue(all(Path(path).is_file() for _, path in stills))
        self.assertEqual(self.dimensions(stills[0][1]), "80x45")

    def test_candidates_match_regrab_and_respect_root(self):
        result = self.cli("grab-frame.py", "candidates", self.src.name, "-o", "still photos")
        paths = [Path(p) for p in result.stdout.splitlines()]
        self.assertEqual(len(paths), 8)
        self.assertEqual(paths[0].parent, self.root / "still photos")
        stamp = re.search(r're-grab full-res with: at ".*?" ([\d.]+)', result.stderr).group(1)
        # First target is .8s and the next actual frame lies at .8333s.
        self.assertEqual(stamp, "0.833")
        self.cli("grab-frame.py", "at", self.src.name, stamp, "-o", "again.jpg")
        self.assertEqual(paths[0].read_bytes(), (self.root / "again.jpg").read_bytes())
        sparse = self.cli("grab-frame.py", "candidates", self.src.name, "--n", "2")
        self.assertEqual(len(sparse.stdout.splitlines()), 2)
        self.assertIn("(9.25s)", sparse.stderr)

    def test_very_short_clip_and_no_upscaling(self):
        self.make_video(rate=30, duration=.02)
        candidates = self.cli("grab-frame.py", "candidates", self.src.name, "--max-edge", "480")
        self.assertEqual(len(candidates.stdout.splitlines()), 1)
        self.assertEqual(self.dimensions(candidates.stdout.strip()), "160x90")
        self.assertIn("[00:00.00]", self.review().stdout)
        self.make_video(rate=1)
        sparse = self.cli("grab-frame.py", "candidates", self.src.name, "--n", "2")
        self.assertEqual(len(sparse.stdout.splitlines()), 2)
        self.assertIn("(9.0s)", sparse.stderr)

    def test_cache_checks_settings_video_and_each_image(self):
        opts = ["--cache-dir", "cache", "--max-edge", "80"]
        first = self.review(*opts)
        again = self.review(*opts)
        self.assertIn("cache hit", again.stderr)
        self.assertEqual(first.stdout, again.stdout)
        image = next((self.root / "cache").glob("*/*.jpg"))
        original = image.read_bytes()
        image.write_bytes(b"x" * len(original))
        self.assertNotIn("cache hit", self.review(*opts).stderr)
        self.assertEqual(image.read_bytes(), original)
        self.assertNotIn("cache hit", self.review("--cache-dir", "cache").stderr)
        self.assertNotIn("cache hit", self.cli("grab-frame.py", "candidates", self.src.name, *opts).stderr)
        self.assertIn("cache hit", self.cli("grab-frame.py", "candidates", self.src.name, *opts).stderr)
        # Replace bytes without changing size or mtime. Metadata alone cannot establish a hit.
        stat = self.src.stat()
        data = self.src.read_bytes()
        self.assertIn(b"ftyp", data)
        self.src.write_bytes(data.replace(b"isom", b"iso2", 1))
        os.utime(self.src, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertNotIn("cache hit", self.review(*opts).stderr)

    def test_review_board_includes_stills_and_a_relative_video_link(self):
        page = self.root / "proof" / "notes.html"
        self.review("--board", page, "--max-edge", "64")
        html = page.read_text(encoding="utf-8")
        self.assertNotIn("/*REEL_DATA*/", html)
        self.assertIn("../sample%20clip.mp4", html)
        self.assertIn("/9j/", html)  # base64 JPEG header
        self.assertNotIn(self.root.as_posix(), html)
        self.review("--board", self.src.name, success=False)
        self.review("--board", page, "--out", page, success=False)

    def test_failed_extraction_preserves_existing_output(self):
        cover = self.root / "cover.png"
        cover.write_bytes(b"existing")
        self.cli("grab-frame.py", "at", self.src.name, "90", "-o", cover.name, success=False)
        self.assertEqual(cover.read_bytes(), b"existing")
        self.cli("review.py", self.src.name, "--engine", "frames",
                 "--out", self.src.name, success=False)
        alias = self.src.with_name(self.src.name.upper())
        if alias.exists():
            self.review("--out", alias, success=False)
        self.src.write_bytes(b"invalid video")
        result = self.cli("review.py", self.src.name, "--engine", "frames", success=False)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(any(self.root.glob("reel-review-*")))
