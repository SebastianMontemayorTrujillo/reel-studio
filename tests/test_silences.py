import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from scripts import silences


class SilenceTests(unittest.TestCase):
    def test_invalid_settings_fail_before_processing(self):
        for settings in ({"threshold_db": 1}, {"threshold_db": float("nan")},
                         {"min_silence": 0}, {"padding": -0.1}, {"padding": float("inf")}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                silences.detect_silences(Path("dummy.mp4"), **settings)

    def test_short_gaps_and_padding_do_not_split_speech(self):
        result = silences._spans([(0.3, 0.4), (0.9, 1.2)], 2, 0.2, 0.16)
        self.assertEqual(result["keep"], [[0, 2]])
        self.assertEqual(result["cut"], [])

    def test_trailing_silence_and_unrelated_text(self):
        log = ("    title: silence_start: 0\n"
               "[silencedetect @ 0x123] silence_start: 1.2e-1\n")
        self.assertEqual(list(silences._gaps(log, 3)), [(0.12, 3)])

    def test_malformed_event_stream_is_rejected(self):
        edge = "[silencedetect @ 0x123] silence_"
        for log in (f"{edge}end: 1", f"{edge}start: 2\n{edge}end: 1",
                    f"{edge}start: 1\n{edge}start: 2"):
            with self.subTest(log=log), self.assertRaises(ValueError):
                list(silences._gaps(log, 4))

    def test_failed_process_never_emits_partial_result(self):
        result = subprocess.CompletedProcess(["ffmpeg"], 1, "", "decoder error")
        with patch.object(subprocess, "run", return_value=result):
            with self.assertRaisesRegex(RuntimeError, "ffmpeg failed: decoder error"):
                silences._run(["ffmpeg"])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class SilenceMediaTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clip = self.root / "clip one.wav"

    def audio(self, *blocks):
        """Generate precise samples. Positive lengths are sound, negative are silence."""
        with wave.open(str(self.clip), "wb") as out:
            out.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            for millis in blocks:
                sample = b"\x00\x40" if millis > 0 else b"\x00\x00"
                out.writeframes(sample * (abs(millis) * 16))

    def cli(self, *args):
        return subprocess.run([sys.executable, silences.__file__, *args],
                              env={**os.environ, "REEL_STUDIO_ROOT": str(self.root)},
                              capture_output=True, text=True)

    def test_edge_gaps_padding_and_json(self):
        # Preserve even a 40ms sound between pauses. Ignore the short final pause.
        self.audio(-500, 400, -500, 40, -400, 300, -120, 100, -500)
        plan = silences.detect_silences(self.clip)
        self.assertEqual(plan["keep"], [[0.42, 0.98], [1.32, 1.52], [1.76, 2.44]])
        self.assertEqual(plan["cut"], [[0, 0.42], [0.98, 1.32], [1.52, 1.76], [2.44, 2.86]])
        process = self.cli(self.clip.name, "--min-silence", "0.3", "--padding", "0.08", "--json")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout), plan)

    def test_existing_text_cli_defaults(self):
        self.audio(900, -400, 900)
        process = self.cli(self.clip.name)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("## CUT", process.stdout)
        self.assertIn("## KEEP", process.stdout)
        self.assertIn("[00:00.00 -> 00:02.20]", process.stdout)

    def test_continuous_and_all_silent_clips(self):
        self.audio(1000)
        self.assertEqual(silences.detect_silences(self.clip)["keep"], [[0, 1]])
        for millis in (120, 1700):
            self.audio(-millis)
            self.assertEqual(silences.detect_silences(self.clip)["keep"], [])

    def test_missing_or_delayed_audio(self):
        video = self.root / "silent.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=s=32x32:d=2:r=10", "-c:v", "ffv1", str(video)], check=True)
        failed = self.cli(video.name, "--json")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("no audio", failed.stderr)
        self.assertEqual(failed.stdout, "")

        self.audio(1000)
        muxed = self.root / "delayed.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-itsoffset", "0.5",
                        "-i", str(self.clip), "-c", "copy", str(muxed)], check=True)
        self.assertEqual(silences.detect_silences(muxed)["keep"], [[0.42, 1.58]])

    def test_invalid_media_cli(self):
        self.clip.write_bytes(b"invalid media")
        failed = self.cli(self.clip.name, "--json")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("ffprobe failed", failed.stderr)
        self.assertEqual(failed.stdout, "")


if __name__ == "__main__":
    unittest.main()
