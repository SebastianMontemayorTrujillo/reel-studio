"""Exercise the real transcription CLI with a fake local Whisper model."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts import transcribe


class TranscriptionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.video = self.root / "take.mp4"
        self.video.write_bytes(b"one")
        self.words = [SimpleNamespace(word=text, start=start, end=end)
                      for text, start, end in [(" ¡Hola", 0.155, 0.377), (" mundo!", 0.4, 0.65),
                                               (" ¿Cómo", 1.5, 1.823), (" estás?", 1.9, 2.0)]]
        self.segment = SimpleNamespace(start=0.15, end=2, text=" ¡Hola mundo! ¿Cómo estás?",
                                       words=self.words)
        self.model = Mock()
        self.model.return_value.transcribe.return_value = (
            [self.segment], SimpleNamespace(language="es", duration=2.5)
        )

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        fake = SimpleNamespace(WhisperModel=self.model)
        with patch.object(transcribe, "PROJECT_ROOT", self.root), \
                patch.dict(sys.modules, {"faster_whisper": fake}), \
                patch.object(sys, "argv", ["transcribe.py", self.video.name, *args]), \
                redirect_stdout(out), redirect_stderr(err):
            transcribe.main()
        return out.getvalue(), err.getvalue()

    def read(self, name):
        return (self.root / name).read_text(encoding="utf-8")

    def test_default_keeps_markdown_and_skips_word_alignment(self):
        out, _ = self.cli("--out", "draft/script.md")
        self.model.assert_called_once_with("base.en", device="cpu", compute_type="int8")
        self.model.return_value.transcribe.assert_called_once_with(
            str(self.video.resolve()), beam_size=5, vad_filter=True, word_timestamps=False)
        self.assertIn("[00:00] ¡Hola mundo! ¿Cómo estás?", out)
        self.assertEqual(out, self.read("draft/script.md"))

    def test_spanish_single_pass_multiple_formats_split_on_pause(self):
        self.cli("--language", "es", "--fast", "--srt", "draft.srt", "--vtt", "draft.vtt")
        self.model.assert_called_once_with("base", device="cpu", compute_type="int8")
        self.model.return_value.transcribe.assert_called_once_with(
            str(self.video.resolve()), beam_size=1, vad_filter=True, word_timestamps=True,
            language="es", best_of=1, temperature=0.0)
        self.assertEqual(self.read("draft.srt"),
                         "1\n00:00:00,155 --> 00:00:00,650\n¡Hola mundo!\n\n"
                         "2\n00:00:01,500 --> 00:00:02,000\n¿Cómo estás?\n\n")
        self.assertEqual(self.read("draft.vtt"),
                         "WEBVTT\n\n00:00:00.155 --> 00:00:00.650\n¡Hola mundo!\n\n"
                         "00:00:01.500 --> 00:00:02.000\n¿Cómo estás?\n\n")

    def test_fallback_cues_and_autodetection(self):
        self.segment.words = None
        self.segment.text = "uno &\ndos <tres>"
        self.segment.start = 3599.9
        self.segment.end = 3600.3
        _, err = self.cli("--language", "auto", "--words-per-cue", "2", "--vtt", "draft.vtt")
        self.assertIn("estimating word timing", err)
        self.assertIn("00:59:59.900 --> 01:00:00.100\nuno &amp;\n", self.read("draft.vtt"))
        self.assertIn("01:00:00.100 --> 01:00:00.300\ndos &lt;tres&gt;\n", self.read("draft.vtt"))
        self.assertEqual(self.model.call_args.args[0], "base")
        self.assertNotIn("language", self.model.return_value.transcribe.call_args.kwargs)

    def test_cache_reuses_words_and_invalidates_on_content_settings_or_corruption(self):
        options = ("--cache-dir", ".reel-cache")
        out, _ = self.cli(*options)
        cached, err = self.cli(*options, "--srt", "draft.srt", "--words-per-cue", "1")
        self.assertIn("reusing", err)
        self.assertEqual(out, cached)
        self.assertEqual(self.model.call_count, 1)
        self.assertEqual(self.read("draft.srt").count(" --> "), 4)
        cache = next((self.root / ".reel-cache").glob("*.json"))
        data = json.loads(cache.read_text(encoding="utf-8"))
        data["transcript"]["segments"][0]["text"] = "unrelated"
        cache.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.cli(*options)[0], out)
        cache.write_text("{", encoding="utf-8")
        self.cli(*options)
        self.video.write_bytes(b"two")
        self.cli(*options)
        self.cli(*options, "--fast")
        self.cli(*options, "--language", "es")
        self.cli(*options, "--model", "tiny.en")
        self.assertEqual(self.model.call_count, 7)

    def test_invalid_paths_or_options_never_start_inference(self):
        if (self.root / "TAKE.MP4").exists():
            with self.assertRaises(SystemExit):
                self.cli("--out", "TAKE.MP4")
        for flags in [("--vtt", "take.mp4"), ("--srt", "x", "--out", "./x"),
                      ("--language", "es", "--model", "tiny.en"), ("--words-per-cue", "0")]:
            with self.subTest(flags=flags), self.assertRaises(SystemExit):
                self.cli(*flags)
        self.model.assert_not_called()
        self.assertEqual(self.video.read_bytes(), b"one")

    def test_silent_clip_does_not_invent_speech(self):
        self.model.return_value.transcribe.return_value = (
            [], SimpleNamespace(language="?", duration=1.0))
        out, _ = self.cli("--srt", "silent.srt", "--vtt", "silent.vtt")
        self.assertIn("no speech detected", out)
        self.assertEqual(self.read("silent.srt"), "")
        self.assertEqual(self.read("silent.vtt"), "WEBVTT\n\n")

    def test_incompatible_pyav_reports_fix_before_writing(self):
        self.model.return_value.transcribe.side_effect = TypeError(
            "open() got an unexpected keyword argument 'metadata_errors'")
        with patch.object(transcribe, "die", side_effect=SystemExit) as fail, \
                self.assertRaises(SystemExit):
            self.cli("--out", "draft.md")
        self.assertIn('pip install "av<19"', fail.call_args.args[0])
        self.assertFalse((self.root / "draft.md").exists())


if __name__ == "__main__":
    unittest.main()
