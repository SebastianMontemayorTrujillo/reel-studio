"""Exercise the public render CLI against tiny, locally generated media."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


RENDER = Path(__file__).resolve().parents[1] / "scripts" / "render.py"
sys.path.insert(0, str(RENDER.parent))
import render_graph


class FilterScriptTests(unittest.TestCase):
    @patch("render_graph.subprocess.run")
    def test_file_option_follows_installed_ffmpeg(self, run):
        run.return_value.returncode = 0
        run.return_value.stdout = b"-filter_complex_script filename  read filtergraph"
        self.assertEqual(render_graph.filter_script_option(), "-filter_complex_script")
        run.return_value.stdout = b"-filter_complex <graph_description>  create filtergraph"
        self.assertEqual(render_graph.filter_script_option(), "-/filter_complex")
        run.return_value.returncode = 1
        with self.assertRaises(RuntimeError):
            render_graph.filter_script_option()


def ffmpeg(*args):
    return subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", *args], timeout=30)


def frame(path, seconds, size="1:1"):
    return ffmpeg("-ss", str(seconds), "-i", path, "-frames:v", "1",
                  "-vf", f"scale={size}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-")


def peak(path, seconds):
    """Peak amplitude in unsigned PCM, where 128 is silence."""
    samples = ffmpeg("-ss", str(seconds), "-i", path, "-t", "0.08", "-vn", "-ac", "1",
                     "-ar", "8000", "-f", "u8", "-")
    return max(abs(x - 128) for x in samples)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.cwd = Path(folder.name)
        cls.root = cls.cwd / "project with spaces"
        cls.root.mkdir()
        # Red for one second, green for one second, silent across the cut.
        ffmpeg("-f", "lavfi", "-i",
               "color=red:s=160x90:r=30:d=2,drawbox=c=lime:t=fill:enable='gte(t,1)'",
               "-f", "lavfi", "-i",
               "aevalsrc='0.2*sin(440*2*PI*t)*not(between(t,0.5,1.5))':d=2:s=48000",
               "-c:v", "libx264", "-c:a", "pcm_s16le", cls.root / "take.mov")
        ffmpeg("-f", "lavfi", "-i", "color=blue:s=90x160:r=30:d=1", "-c:v", "libx264",
               cls.root / "silent.mp4")

    def render(self, *args, fails=False):
        proc = subprocess.run([sys.executable, str(RENDER), *args], cwd=self.cwd,
                              env=dict(os.environ, REEL_STUDIO_ROOT=str(self.root)),
                              capture_output=True, text=True, timeout=60)
        if fails:
            self.assertNotEqual(proc.returncode, 0, proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
            self.assertTrue(proc.stderr.strip())
        else:
            self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def check_media(self, path, size, duration, audio=True):
        streams = json.loads(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", path],
            timeout=10))["streams"]
        video, = [s for s in streams if s["codec_type"] == "video"]
        self.assertEqual((video["width"], video["height"]), size)
        self.assertEqual(video["codec_name"], "h264")
        self.assertEqual(video["pix_fmt"], "yuv420p")
        self.assertEqual(sum(s["codec_type"] == "audio" for s in streams), int(audio))
        for stream in streams:
            self.assertAlmostEqual(float(stream["duration"]), duration, delta=0.06)

    def test_trim_speed_and_multiple_aspects(self):
        self.render("take.mov", "--quality", "draft", "--aspect", "9:16,1:1,16:9,4:5",
                    "--start", "0.4", "--end", "1.6", "--speed", "2", "-o", "batch.mp4")
        for suffix, size in [("9x16", (540, 960)), ("1x1", (540, 540)),
                             ("16x9", (960, 540)), ("4x5", (432, 540))]:
            path = self.root / f"batch-{suffix}.mp4"
            self.check_media(path, size, 0.6)
            self.assertGreater(frame(path, 0.1)[0], 200)
            self.assertGreater(frame(path, 0.5)[1], 200)

    def test_speed_change_excludes_audio_outside_trim(self):
        self.render("take.mov", "--start", "0.5", "--end", "1.5", "--speed", "2",
                    "--quality", "draft", "-o", "quiet.mp4")
        audio = ffmpeg("-i", self.root / "quiet.mp4", "-vn", "-ac", "1", "-f", "s16le", "-")
        self.assertTrue(audio and not any(audio))

    def test_trim_to_last_held_frame(self):
        for rate in (24, 25):
            with self.subTest(rate=rate):
                video = self.root / f"held-{rate}.mp4"
                ffmpeg("-f", "lavfi", "-i",
                       f"color=red:s=96x96:r={rate}:d=1,drawbox=c=blue:t=fill:enable='eq(n,{rate-1})'",
                       "-c:v", "libx264", video)
                output = self.root / f"last-{rate}.mp4"
                self.render(video, "--quality", "draft", "--start", str(29 / 30), "-o", output)
                self.check_media(output, (540, 960), 1 / 30, audio=False)
                self.assertGreater(frame(output, 0)[2], 200)

    def test_single_frame_cuts_and_swapped_cache_entries(self):
        args = ["take.mov", "silent.mp4", "--quality", "draft", "--aspect", "9:16,1:1",
                "--end", "0.033333", "--mute", "-o", "short.mp4"]
        self.render(*args)
        square, portrait = self.root / "short-1x1.mp4", self.root / "short-9x16.mp4"
        self.check_media(square, (540, 540), 2/30, audio=False)
        for suffix in ("", ".render.json"):
            shutil.copyfile(str(portrait)+suffix, str(square)+suffix)
        self.render(*args, fails=True)

    def test_silence_cut_keeps_audio_and_video_in_sync(self):
        self.render("take.mov", "--quality", "draft", "--remove-silence", "-o", "cut.mp4")
        path = self.root / "cut.mp4"
        self.check_media(path, (540, 960), 1.16)  # 0.08s padding on each side
        self.assertGreater(frame(path, 0.2)[0], 200)
        self.assertGreater(frame(path, 0.9)[1], 200)
        self.assertGreater(peak(path, 0.2), 5)
        self.assertGreater(peak(path, 0.9), 5)
        self.assertLess(peak(path, 0.54), 3)

    def test_dry_run_exposes_editable_source_ranges(self):
        raw = self.render("take.mov", "--remove-silence", "--dry-run", "-o", "unused.mp4")
        self.assertFalse((self.root / "unused.mp4").exists())
        plan = json.loads(raw)
        clip, = plan["clips"]
        self.assertFalse(clip.get("remove_silence"))
        first, last = clip["keep"]
        self.assertAlmostEqual(first[1], 0.58, delta=0.002)
        self.assertAlmostEqual(last[0], 1.42, delta=0.002)
        path = self.root / "manual.json"
        clip["keep"] = [[1.5, 2]]
        path.write_text(json.dumps(plan), encoding="utf-8")
        self.render("--plan", "manual.json", "--quality", "draft", "-o", "manual.mp4")
        output = self.root / "manual.mp4"
        self.check_media(output, (540, 960), 0.5)
        self.assertGreater(frame(output, 0.2)[1], 200)
        clip["keep"] = [[0, 1], [0.5, 1.5]]
        path.write_text(json.dumps(plan), encoding="utf-8")
        self.render("--plan", "manual.json", "--dry-run", fails=True)

    def test_fade_from_silent_clip_into_speech(self):
        self.render("silent.mp4", "take.mov", "--quality", "draft", "--fit", "blur",
                    "--transition", "fade", "--transition-seconds", "0.4", "-o", "fade.mp4")
        path = self.root / "fade.mp4"
        self.check_media(path, (540, 960), 2.6)
        self.assertGreater(frame(path, 0.2)[2], 200)
        red, _, blue = frame(path, 0.8)
        self.assertGreater(min(red, blue), 60)
        self.assertGreater(frame(path, 1.2)[0], 200)
        self.assertLess(peak(path, 0.1), 3)
        self.assertGreater(peak(path, 1.0), 5)

    def test_hard_cut_preserves_muted_tail_and_grayscale_look(self):
        self.render("take.mov", "silent.mp4", "--quality", "draft", "--end", "0.4",
                    "--look", "mono", "-o", "joined.mp4")
        path = self.root / "joined.mp4"
        self.check_media(path, (540, 960), 0.8)
        # Very small RGB downscales can introduce a slight color cast.
        before, after = frame(path, 0.1, "16:16"), frame(path, 0.6, "16:16")
        self.assertLess(max(before) - min(before), 5)
        self.assertLess(max(after) - min(after), 5)
        self.assertGreater(before[0] - after[0], 25)
        self.assertGreater(peak(path, 0.1), 5)
        self.assertLess(peak(path, 0.6), 3)

    def test_plan_with_timed_overlay_and_looped_music(self):
        ffmpeg("-f", "lavfi", "-i", "sine=f=220:d=0.25", self.root / "bed.wav")
        plan = {
            "clips": [{"file": "take.mov", "end": 1, "mute": True}],
            "overlays": [{"file": "silent.mp4", "at": 0.2, "duration": 0.4, "layout": "fill"}],
            "music": "bed.wav", "music_db": -3,
        }
        (self.root / "edit.json").write_text(json.dumps(plan), encoding="utf-8")
        self.render("--plan", "edit.json", "--quality", "draft", "-o", "plan.mp4")
        path = self.root / "plan.mp4"
        self.check_media(path, (540, 960), 1)
        self.assertGreater(frame(path, 0.1)[0], 200)
        self.assertGreater(frame(path, 0.4)[2], 200)
        self.assertGreater(frame(path, 0.8)[0], 200)
        self.assertGreater(peak(path, 0.65), 2)

    def test_caption_visible_only_during_cue(self):
        if b" subtitles " not in ffmpeg("-filters"):
            self.skipTest("FFmpeg needs libass to burn captions")
        name = "speaker's captions.srt"
        captions = self.root / name
        captions.write_text("1\n00:00:00,200 --> 00:00:00,600\nHELLO WORLD\n", encoding="utf-8")
        args = ["silent.mp4", "--captions", name, "-o", "captioned.mp4"]
        self.render(*args)
        path = self.root / "captioned.mp4"
        self.check_media(path, (1080, 1920), 1, audio=False)
        # A plain blue frame has no red. White caption strokes add red.
        self.assertGreater(max(frame(path, 0.4, "270:480")[::3]), 150)
        self.assertLess(max(frame(path, 0.8, "270:480")[::3]), 20)
        # A copy edit must invalidate the cache even if size and mtime are unchanged.
        stat = captions.stat()
        captions.write_bytes(captions.read_bytes().replace(b"WORLD", b"AGAIN"))
        os.utime(captions, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.render(*args, fails=True)

    def test_cache_reuse_and_output_protection(self):
        args = ["take.mov", "--quality", "draft", "--end", "0.3", "-o", "cached.mp4"]
        self.render(*args)
        path = self.root / "cached.mp4"
        modified = path.stat().st_mtime_ns
        self.render(*args)
        self.assertEqual(path.stat().st_mtime_ns, modified)
        self.render(*args, "--mute", fails=True)
        self.assertEqual(path.stat().st_mtime_ns, modified)
        self.render(*args, "--mute", "--force")
        self.check_media(path, (540, 960), 0.3, audio=False)
        path.write_bytes(b"replacement")
        self.render(*args, "--mute", fails=True)
        self.assertEqual(path.read_bytes(), b"replacement")

    def test_bad_inputs_and_source_alias_do_not_write(self):
        source = self.root / "original.mp4"
        shutil.copyfile(self.root / "silent.mp4", source)
        self.render("original.mp4", "-o", "./original.mp4", "--force", fails=True)
        self.render("original.mp4", "-o", "new/../original.mp4", "--force", fails=True)
        if (self.root / "ORIGINAL.mp4").exists():
            self.render("original.mp4", "-o", "ORIGINAL.mp4", "--force", fails=True)
        self.assertEqual(source.read_bytes(), (self.root / "silent.mp4").read_bytes())
        for opts in [["--start", "0.9", "--end", "0.2"], ["--speed", "nan"],
                     ["--aspect", "9:16,bad"], ["--remove-silence"]]:
            with self.subTest(opts=opts):
                self.render("silent.mp4", *opts, "-o", "bad.mp4", fails=True)
                self.assertFalse(list(self.root.glob("bad*.mp4")))
