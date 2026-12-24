"""Exercise half-open selections on the edited frame clock."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from array import array
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import render
from render_plan import Segment, Timeline


def ffmpeg(*args):
    return subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", *args], timeout=30)


class RangeTests(unittest.TestCase):
    def test_captions_and_unmixed_music_prune_clips_but_voice_mix_does_not(self):
        for speech, music in ((True, False), (False, True), (True, True)):
            with self.subTest(speech=speech, music=music):
                plan = {"clips": [{"file": "unused.mp4"}, {"file": "long.mov"}],
                        "captions": "text.srt", "overlays": [], "quality": "draft",
                        "range_frames": [4800, 4890]}
                if music:
                    plan.update(music="bed.wav", music_db=-6)
                timeline = Timeline([Segment(0, 1, [(0, 30)], 30, speech),
                                     Segment(0, 180, [(0, 5400)], 5400, False)],
                                    [], 5430, 0, speech)
                selected, result = render.select_range(plan, timeline)
                if speech and music:
                    self.assertIs(result, timeline)
                    self.assertEqual(selected["_range"], (4800, 4890))
                else:
                    self.assertEqual(result.frames, 90)
                    self.assertEqual(selected["clips"], plan["clips"][1:])
                    self.assertEqual(result.segments[0].spans, [(4770, 4860)])

    @patch("render_graph.filter_script_option", new=lambda: "-/filter_complex")
    def test_late_selection_prunes_sources_and_bounds_decode_on_original_seek_grid(self):
        plan = {"clips": [{"file": "unused.mp4"}, {"file": "long.mov"}],
                "overlays": [], "quality": "draft", "range_frames": [4834, 4924]}
        segments = [Segment(0, 1, [(0, 30)], 30, True),
                    Segment(0.125, 180, [(0, 5400)], 5400, False)]
        original = Timeline(segments, [], 5430, 0, True)
        selected, timeline = render.select_range(plan, original)
        with tempfile.TemporaryDirectory() as tmp:
            cmd = render.command(selected, timeline, {"1:1": "out.mp4"}, Path(tmp))
        self.assertNotIn("unused.mp4", cmd)
        self.assertEqual(cmd.count("-i"), 1)
        seek = float(cmd[cmd.index("-ss") + 1])
        self.assertEqual((seek - 0.125) % 1, 0)
        self.assertGreater(seek, 157)
        self.assertLess(float(cmd[cmd.index("-t") + 1]), 6)
        self.assertEqual(timeline.frames, 90)
        self.assertTrue(timeline.audio)  # The full edit has a soundtrack, silent here.
        self.assertEqual(original.segments[1].spans, [(0, 5400)])
        self.assertEqual(len(plan["clips"]), 2)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class RangeMediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        voice = "aevalsrc='0.2*sin((431+23*t)*2*PI*t)':s=48000:d=2"
        if b" flite " in ffmpeg("-filters"):
            voice = "flite=text='Every word in this recording should line up',aresample=48000,atrim=end=2"
        ffmpeg("-f", "lavfi", "-i",
               "color=red:s=96x96:r=30:d=2,drawbox=c=blue:t=fill:enable='gte(t,1)'",
               "-f", "lavfi", "-i", voice,
               "-c:v", "libx264", "-c:a", "pcm_s16le", cls.root / "talk.mov")

    def cli(self, *args, ok=True, progress=False):
        result = subprocess.run(
            [sys.executable, render.__file__, "--quality", "draft", "--aspect", "1:1", *args],
            env=dict(os.environ, REEL_STUDIO_ROOT=str(self.root),
                     REEL_STUDIO_PROGRESS="1" if progress else "0"),
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def compare(self, name, plan):
        """Compare decoded color and PCM across the whole second, allowing codec loss."""
        path = self.root / f"{name}.json"
        path.write_text(json.dumps(plan), encoding="utf-8")
        full, short = self.root / f"{name}.mp4", self.root / f"{name}-short.mp4"
        self.cli("--plan", path, "-o", full)
        result = self.cli("--plan", path, "--range-frames", "15:45", "-o", short)
        self.assertEqual(result.stdout.strip(), str(short))
        info = json.loads(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", short], timeout=10))
        video, audio = info["streams"]
        self.assertEqual((int(video["nb_frames"]), video["avg_frame_rate"]), (30, "30/1"))
        self.assertEqual((audio["time_base"], audio["duration_ts"]), ("1/48000", 48000))

        def colors(file):
            return ffmpeg("-i", file, "-vf", "scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-")

        def sound(file):
            return array("h", ffmpeg("-i", file, "-ac", "1", "-f", "s16le", "-"))

        expected, actual = colors(full)[15*3:45*3], colors(short)
        self.assertEqual(len(actual), 90)
        self.assertLess(max(abs(a-b) for a, b in zip(expected, actual)), 8)
        expected, actual = sound(full)[24000:72000], sound(short)[:48000]
        self.assertEqual(len(actual), 48000)
        error = sum((a-b)**2 for a, b in zip(expected, actual))
        self.assertLess(error, 0.02 * sum(a*a for a in expected))
        return short

    def test_crossfade_and_sound(self):
        self.compare("fade", {"clips": [{"file": "talk.mov", "end": 1},
                                        {"file": "talk.mov", "start": 1}],
                              "transition": "fade", "transition_seconds": 0.4})

    def test_speed_change_across_join(self):
        self.compare("speed", {"clips": [{"file": "talk.mov", "end": 1, "speed": 1.5},
                                         {"file": "talk.mov", "start": 1, "speed": 0.75}]})

    def test_cues_overlay_and_music_stay_on_original_clock(self):
        if b" subtitles " not in ffmpeg("-filters"):
            self.skipTest("requires libass")
        (self.root / "cue.srt").write_text(
            "1\n00:00:00,400 --> 00:00:00,700\nFIRST LINE\n\n"
            "2\n00:00:01,200 --> 00:00:01,700\nNEXT LINE\n", encoding="utf-8")
        ffmpeg("-f", "lavfi", "-i", "sine=f=443:d=0.37", self.root / "bed.wav")
        for name in ("voice", "music", "overlay"):
            with self.subTest(name=name):
                plan = {"clips": [{"file": "talk.mov", "end": 1},
                                  {"file": "talk.mov", "start": 1, "end": 1.7}],
                        "captions": "cue.srt"}
                if name != "voice":
                    plan.update(music="bed.wav", music_db=-6)
                    for clip in plan["clips"]:
                        clip["mute"] = True
                if name == "overlay":
                    plan["overlays"] = [{"file": "talk.mov", "start": 1, "at": 0.8, "duration": 0.2}]
                short = self.compare(name, plan)
                # White glyphs contribute green over red and blue. Both cues cross an endpoint.
                pixels = ffmpeg("-i", short, "-vf", "scale=180:180", "-pix_fmt", "rgb24",
                                "-f", "rawvideo", "-")
                stride = 180*180*3
                visible = [i for i in range(30) if max(pixels[i*stride+1:(i+1)*stride:3]) > 128]
                self.assertEqual(visible, [*range(6), *range(21, 30)])

    def test_keep_intersections_and_muted_tail(self):
        plan = {"clips": [{"file": "talk.mov", "keep": [[0, 0.6], [1.2, 1.8]]},
                          {"file": "talk.mov", "end": 0.5, "mute": True}]}
        self.compare("keeps", plan)
        self.cli("--plan", "keeps.json", "--range-frames", "36:37", "-o", "silent.mp4")
        _, audio, _ = render.probe(self.root / "silent.mp4")
        self.assertEqual(audio["duration_ts"], 1600)
        pcm = ffmpeg("-i", self.root / "silent.mp4", "-f", "s16le", "-")
        self.assertTrue(pcm and not any(pcm))

    def test_invalid_ranges_and_dry_run_round_trip(self):
        for bounds in ("-1:3", "1:1", "2:1", "1.0:2", "1:", "1:2:3", "0:61"):
            with self.subTest(bounds=bounds):
                self.cli("talk.mov", f"--range-frames={bounds}", "-o", "bad.mp4", ok=False)
        self.assertFalse((self.root / "bad.mp4").exists())
        dry = self.cli("talk.mov", "--range-frames", "59:60", "--dry-run")
        plan = json.loads(dry.stdout)
        self.assertEqual(plan["range_frames"], [59, 60])
        self.assertIn("Planned 1 frame,", dry.stderr)
        path = self.root / "dry.json"
        path.write_text(dry.stdout, encoding="utf-8")
        self.cli("--plan", path, "-o", "last.mp4")
        override = self.cli("--plan", path, "--range-frames", "3:20", "--dry-run")
        self.assertEqual(json.loads(override.stdout)["range_frames"], [3, 20])
        for bounds in (None, "1:2", [False, 2], [1, 2.5], [1, 2, 3], [5, 61]):
            with self.subTest(bounds=bounds):
                path.write_text(json.dumps({**plan, "range_frames": bounds}), encoding="utf-8")
                self.cli("--plan", path, "--dry-run", ok=False)

    def test_half_frame_source_end_keeps_original_rounding_after_a_trim(self):
        # Six and eighteen frames at 24 fps are 7.5 and 22.5 editor frames.
        for duration, frames in ((0.25, 8), (0.75, 22)):
            with self.subTest(duration=duration):
                source = self.root / f"film-{frames}.mp4"
                ffmpeg("-f", "lavfi", "-i", f"color=s=96x96:r=24:d={duration}", source)
                args = [source, "--start", str(1/30), "--end", str(duration)]
                out = self.root / f"trim-{frames}.mp4"
                self.cli(*args, "--range-frames", f"0:{frames-1}", "-o", out)
                self.assertEqual(int(render.probe(out)[0]["nb_frames"]), frames - 1)
                self.cli(*args, "--range-frames", f"0:{frames}", "--dry-run", ok=False)

    def test_progress_cache_and_media_change(self):
        source = self.root / "copy.mov"
        shutil.copyfile(self.root / "talk.mov", source)
        target = self.root / "cached.mp4"
        args = [source, "-o", target, "--range-frames", "0:15"]
        lines = self.cli(*args, progress=True).stdout.splitlines()
        self.assertEqual(lines[0], "total_frames=15")
        self.assertIn("progress=end", lines)
        self.assertEqual(lines[-1], str(target))
        record = json.loads(render.manifest(target).read_text(encoding="utf-8"))
        self.assertEqual(record["frames"], 15)
        self.assertEqual(record["plan"]["range_frames"], [0, 15])
        self.assertIn("Reused verified export", self.cli(*args).stderr)
        self.cli(*args[:-1], "15:30", ok=False)
        self.cli(source, "-o", target, ok=False)
        stat = source.stat()
        data = source.read_bytes()
        source.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.cli(*args, ok=False)

    def test_change_to_pruned_input_aborts_before_publication(self):
        other = self.root / "other.mov"
        shutil.copyfile(self.root / "talk.mov", other)
        dry = self.cli("talk.mov", other, "--range-frames", "0:10", "--dry-run")
        target = self.root / "aborted.mp4"
        args = SimpleNamespace(out=target, force=False, plan=None)
        command = render.command

        def change(*values):
            cmd = command(*values)
            self.assertNotIn(str(other), cmd)
            with other.open("ab") as f:
                f.write(b"changed")
            return cmd

        with patch.object(render, "command", change), self.assertRaisesRegex(RuntimeError, "Input changed"):
            render.export(args, json.loads(dry.stdout))
        self.assertFalse(target.exists())
        self.assertFalse(render.manifest(target).exists())
