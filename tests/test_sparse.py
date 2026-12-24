"""Compare sparse seeks with the same graph reading a single continuous input."""

import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import render_graph
from render_plan import FPS, Segment, Timeline, prepare


class WindowTests(unittest.TestCase):
    @patch("render_graph.filter_script_option", new=lambda: "-/filter_complex")
    def inputs(self, spans, copies=1, audio=False):
        clip = {"file": "source.mp4"}
        plan = {"quality": "draft", "clips": [clip] * copies, "overlays": []}
        seg = Segment(0.125, 300, spans, sum(b - a for a, b in spans), audio)
        timeline = Timeline([seg] * copies, [], seg.frames * copies, 0, audio)
        with tempfile.TemporaryDirectory() as tmp:
            cmd = render_graph.command(plan, timeline, {"1:1": "out.mp4"}, Path(tmp))
        return [(float(cmd[i+1]), float(cmd[i+3])) for i, arg in enumerate(cmd) if arg == "-ss"]

    def test_late_keep_stays_on_original_grid_with_handles(self):
        (start, duration), = self.inputs([(4713, 4803)])
        self.assertEqual((start - 0.125) % 1, 0)
        self.assertLessEqual(start, 0.125 + 157.1 - 0.5)
        self.assertGreaterEqual(start + duration, 0.125 + 160.1 + 0.5)
        self.assertLess(duration, 6)

    def test_full_clip_and_dense_speech_stay_on_one_input(self):
        self.assertEqual(self.inputs([(0, 300 * FPS)]), [(0.125, 300)])
        self.assertEqual(len(self.inputs([(i, i + 42) for i in range(0, 9000, 60)])), 1)

    def test_unreliable_or_low_rates_use_continuous_input(self):
        plan = {"clips": [{"file": "source.mp4", "keep": [[11, 12]]}],
                "overlays": [], "transition": "cut"}
        metadata = {"avg_frame_rate": "30/1", "r_frame_rate": "30/1",
                    "nb_frames": "600", "duration": "20.000000"}
        for invalid in [{"avg_frame_rate": None}, {"r_frame_rate": None}, {"avg_frame_rate": "0/0"},
                        {"avg_frame_rate": "4/1", "r_frame_rate": "4/1", "nb_frames": "80"},
                        {"avg_frame_rate": "24/1", "nb_frames": "480"},
                        {"nb_frames": None}, {"duration": None}, {"nb_frames": "N/A"},
                        {"nb_frames": "599"}, {"duration": "19.98"}]:
            video = {**metadata, **invalid}
            with self.subTest(video=video), patch("render_plan.probe", return_value=(video, None, 20)):
                seg, = prepare(plan).segments
                self.assertEqual(render_graph.windows(seg, 7), [seg])

    def test_largest_gaps_first_with_budget_shared_across_clips(self):
        spans = [(i, i + FPS) for i in range(0, 5400, 450)] + [(8900, 9000)]
        for audio in (False, True):
            inputs = self.inputs(spans, copies=3, audio=audio)
            self.assertEqual(len(inputs), 3 + 7)
            self.assertTrue(any(start >= 295 for start, _ in inputs))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class SparseRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.delayed = str(cls.root / "delayed.mov")
        cls.film = str(cls.root / "film.mp4")
        cls.music = str(cls.root / "music.wav")
        for path, rate in [(cls.delayed, "30000/1001"), (cls.film, "24")]:
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=96x96:r={rate}:d=32",
                "-itsoffset", "3.15", "-f", "lavfi", "-i", "sine=f=333:r=44100:d=20",
                "-c:v", "libx264", "-threads:v", "2", "-g", "90",
                "-c:a", "pcm_s16le" if path == cls.delayed else "aac", path,
            ], check=True, timeout=30)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=200:d=0.5",
                        cls.music], check=True, timeout=10)

    def compare(self, clips, inputs, **options):
        plan = {"clips": clips, "quality": "draft", "overlays": [], "transition": "cut", **options}
        timeline = prepare(plan)

        def decode(expected_inputs):
            # Compare every pixel and PCM sample before lossy encoding and AAC padding.
            with patch.object(render_graph, "dimensions", return_value=(96, 96)):
                cmd = render_graph.command(plan, timeline, {"1:1": "out.mp4"}, self.root)
            self.assertEqual(cmd.count("-i"), expected_inputs)
            streams = [cmd[i+1] for i, arg in enumerate(cmd) if arg == "-map"]
            cmd = cmd[:cmd.index("-map")] + ["-y", "-map", streams[0], "-f", "rawvideo", "v.raw"]
            if timeline.audio or "music" in plan:
                cmd += ["-map", streams[1], "-f", "s16le", "a.raw"]
            subprocess.run(cmd, cwd=self.root, check=True, timeout=30)
            result = []
            for name, size in zip(["v.raw", "a.raw"][:len(streams)], [96*96*3//2, 1600*2*2]):
                data = (self.root / name).read_bytes()
                self.assertEqual(len(data), timeline.frames * size)
                result.append(hashlib.sha256(data).digest())
            return result

        with patch.object(render_graph, "windows", side_effect=lambda seg, budget: [seg]):
            continuous = decode(len(clips) + len(plan["overlays"]) + int("music" in plan))
        self.assertEqual(decode(inputs), continuous)

    def test_late_keep_preserves_held_frames(self):
        # Each source holds a frame from before the proposed seek at 9s.
        # Matroska can report 30 fps for both rates despite the three-second gap.
        gap = "select='not(between(t,8,11))'"
        for name, rate, effect in [("variable.mp4", "30", gap), ("variable.mkv", "30", gap),
                                   ("slow.mp4", "1/2", "null")]:
            with self.subTest(name=name):
                video = str(self.root / name)
                subprocess.run([
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=96x96:r={rate}:d=16",
                    "-vf", effect, "-fps_mode", "vfr", "-c:v", "libx264", "-threads:v", "2", video,
                ], check=True, timeout=30)
                self.compare([{"file": video, "keep": [[9.6, 11.3]]}], 1)
                self.compare([{"file": video, "start": 9.6, "end": 10}], 1)

    def test_delayed_audio_and_silent_tail_at_non_unit_speed(self):
        self.compare([{"file": self.delayed, "start": 0.12345, "speed": 1.25,
                       "keep": [[2.7, 3.3], [17.2, 17.9], [27.5, 28.4]]}], 4)

    def test_dense_speech_keeps_decoder_shared(self):
        keeps = [[i, i + 0.4] for i in range(12)]
        self.compare([{"file": self.delayed, "keep": keeps, "speed": 1.5}], 1)

    def test_fractional_boundaries_and_muted_late_cut(self):
        self.compare([{"file": self.film, "start": 0.12345, "keep": [[17.233, 17.966]]}], 2)
        self.compare([{"file": self.film, "mute": True, "keep": [[29.5, 30]]}], 1)

    def test_aac_decoder_state_across_sparse_seeks(self):
        self.compare([{"file": self.film, "keep": [[0.6, 1], [11.4, 12], [21.33, 21.7]]}], 4)

    def test_last_frame_at_half_frame_clip_end(self):
        # 10.45 s rounds up to 314 frames but (10.45 - 9) * 30 falls below 43.5.
        self.compare([{"file": self.delayed, "end": 10.45, "keep": [[9.6, 10.45]]}], 2)

    def test_sparse_cut_then_transition_overlay_and_music(self):
        self.compare([{"file": self.delayed, "keep": [[3.1, 3.5], [20.5, 21]], "look": "warm"},
                      {"file": self.film, "mute": True, "end": 0.5}], 6,
                     overlays=[{"file": self.film, "at": 0.2, "duration": 0.4, "layout": "inset"}],
                     music=self.music, music_db=-6, transition="fade", transition_seconds=0.2)
