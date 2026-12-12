"""Studio snapshots, cancellation and registered downloads. All media is local."""

import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from studio_jobs import Jobs, validate_edit


def request():
    clip = dict(id="c", asset="v", start=3, end=18, speed=0.5, mute=False,
                fit="cover", focus=0.5, look="warm")
    edit = dict(name="My cut", aspect="16:9", clips=[clip], music="m", musicDb=-6,
                captions=[dict(start=2, end=20, text="Première\nprise")],
                shorts=[dict(name="Intro", start=5, end=25, stale=False)])
    return dict(edit=edit, quality="draft", aspects=["9:16", "1:1"], range=[5, 25])


class JobTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve() / "test project"
        self.root.mkdir()
        self.jobs = Jobs(self.root)
        self.addCleanup(self.jobs.close)
        self.paths = dict(v=self.root / "take 1.mp4", m=self.root / "music.wav")
        self.assets = dict(v=dict(kind="video", frames=18, audio=False, duration=0.59),
                           m=dict(kind="audio", frames=30, audio=True, duration=1.0))
        for path in self.paths.values():
            path.touch()

    def wait_for(self, job, *, progress=False):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            state = self.jobs.status(job)
            if state["status"] not in ("running", "queued") or progress and state["progress"]:
                return state
            time.sleep(0.02)
        self.fail(f"Timed out waiting for {job}")

    def test_strict_snapshot_fields_and_half_open_bounds(self):
        for key, value in [
            ("output", "/tmp/surprise"), ("edit.music", "../../elsewhere"),
            ("edit.music", "v"), ("edit.musicDb", float("nan")), ("edit.name", None),
            ("edit.clips.0.file", "arbitrary"), ("edit.clips.0.asset", "unknown"),
            ("edit.clips.0.asset", "m"), ("edit.clips.0.start", -1),
            ("edit.clips.0.end", 19), ("edit.clips.0.end", 3),
            ("edit.clips.0.speed", True), ("edit.clips.0.speed", 1.2),
            ("edit.clips.0.focus", 1.1), ("edit.clips.0.focus", 10**500),
            ("edit.clips.0.mute", 0), ("edit.clips.0.fit", "stretch"),
            ("edit.clips.0.look", []), ("edit.clips.0.id", {}),
            ("edit.captions.0.start", 2.5), ("edit.captions.0.text", "a\n\nb"),
            ("edit.captions.0.text", "one\n00:00:02,000 --> 00:00:03,000\ntwo"),
            ("edit.captions.0.text", "\ud800"), ("edit.shorts.0.stale", True),
            ("edit.shorts.0.stale", "no"), ("edit.shorts.0.end", 31),
            ("quality", "quick"), ("aspects", ["9:16", "9:16"]), ("aspects", []),
            ("aspects", [{}]), ("range", [True, 10]), ("range", [10, 10]),
            ("range", [2, 31]), ("range", "5:25"),
        ]:
            with self.subTest(field=key, value=value):
                body = request()
                obj = body
                *keys, field = key.split(".")
                for step in keys:
                    obj = obj[int(step)] if isinstance(obj, list) else obj[step]
                obj[field] = value
                with self.assertRaises(ValueError):
                    self.jobs.start(body, self.paths, assets=self.assets)
        edit = request()["edit"]
        edit["clips"] *= 2
        with self.assertRaises(ValueError):
            validate_edit(edit, self.paths)
        self.assertFalse(list(self.root.rglob("plan.json")))

    def test_save_allows_work_in_progress_but_export_requires_valid_cues(self):
        body = request()
        edit = body["edit"]
        edit["shorts"][0].update(stale=True, end=31)
        edit["captions"][0]["end"] = 31
        body["range"] = None
        validate_edit(edit, self.paths, assets=self.assets)
        with self.assertRaisesRegex(ValueError, "[Cc]aption"):
            self.jobs.start(body, self.paths)
        edit["clips"].clear()
        validate_edit(edit, self.paths)
        with self.assertRaisesRegex(ValueError, "clip"):
            self.jobs.start(body, self.paths)

    def test_missing_and_replaced_files(self):
        source = self.paths["v"]
        source.unlink()
        with self.assertRaises(ValueError):
            self.jobs.start(request(), self.paths)
        try:
            source.symlink_to(self.paths["m"])
        except OSError:
            self.skipTest("Requires symlink support")
        with self.assertRaises(ValueError):
            self.jobs.start(request(), self.paths)

    def test_busy_cancel_and_close_terminate_child_and_publish_nothing(self):
        script = self.root / "slow.py"
        script.write_text("""
import os, pathlib, subprocess, sys, time
assert os.environ['REEL_STUDIO_PROGRESS'] == '1'
pathlib.Path(sys.argv[sys.argv.index('-o') + 1]).write_bytes(b'partial')
child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(6)'])
print('total_frames=30', flush=True)
print('frame=   15', flush=True)
child.wait()
""")
        body = dict(request(), aspects=["1:1"], range=None)
        with patch("studio_jobs.RENDER", script):
            job = self.jobs.start(body, self.paths)["id"]
            state = self.wait_for(job, progress=True)
            self.assertEqual((state["status"], state["progress"]), ("running", 0.5))
            self.assertFalse(state["files"])
            with self.assertRaises(RuntimeError):
                self.jobs.start(body, self.paths)
            with self.assertRaises(KeyError):
                self.jobs.cancel("other")
            for name in ("cut.mp4", "plan.json"):
                with self.assertRaises(KeyError):
                    self.jobs.file(job, name)
            start = time.monotonic()
            self.assertEqual(self.jobs.cancel(job)["status"], "canceled")
            self.assertLess(time.monotonic() - start, 4)
            self.assertFalse(self.jobs.status(job)["files"])
            with self.assertRaises(KeyError):
                self.jobs.file(job, "cut.mp4")
            second = self.jobs.start(body, self.paths)["id"]
            self.jobs.close()
            self.assertEqual(self.jobs.status(second)["status"], "canceled")
        self.assertFalse(list(self.root.rglob("cut.mp4")))

    def test_failure_is_private_and_recoverable(self):
        fail = self.root / "fail.py"
        fail.write_text("import sys\nsys.exit('error: No space left on device ' + __file__)")
        with patch("studio_jobs.RENDER", fail):
            job = self.jobs.start(request(), self.paths)["id"]
            state = self.wait_for(job)
            self.assertEqual(state["status"], "failed")
            self.assertIn("space", state["error"])
            self.assertNotIn(str(self.root), json.dumps(state))
            self.assertEqual(state["files"], [])
            with self.assertRaises(KeyError):
                self.jobs.file(job, "plan.json")
            fail.write_text("print('some-other-file.mp4')")
            retry = self.jobs.start(request(), self.paths)["id"]
            self.assertEqual(self.wait_for(retry)["status"], "failed")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_decoded_short_preserves_one_frame_caption_and_exclusive_ends(self):
        if b" subtitles " not in subprocess.check_output(["ffmpeg", "-v", "error", "-filters"]):
            self.skipTest("FFmpeg needs libass for captions")
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "lavfi",
                        "-i", "color=black:s=192x192:r=30:d=4", self.paths["v"]],
                       check=True, timeout=15)
        start, end = 4, 115
        body = dict(request(), aspects=["1:1"], range=[start, end])
        edit = body["edit"]
        edit["clips"][0].update(start=0, end=120, speed=1, look="original")
        edit["shorts"][0].update(start=start, end=end)
        edit["music"] = None
        # Frame 111 lands on 3700 ms, but floating-point PTS can truncate to 3699.
        edit["captions"] = [dict(start=a, end=b, text="WHITE")
                            for a, b in [(5, 6), (8, 11), (14, 18), (111, 112)]]
        job = self.jobs.start(body, self.paths)["id"]
        state = self.wait_for(job)
        self.assertEqual(state["status"], "done", state)
        pixels = subprocess.check_output([
            "ffmpeg", "-v", "error", "-nostdin", "-i", self.jobs.file(job, "cut.mp4"),
            "-vf", "scale=192:192", "-pix_fmt", "gray", "-f", "rawvideo", "-"], timeout=15)
        stride = 192 * 192
        self.assertEqual(len(pixels), (end - start) * stride)
        visible = [start + i for i in range(end - start) if max(pixels[i*stride:(i+1)*stride]) > 150]
        self.assertEqual(visible, [5, 8, 9, 10, 14, 15, 16, 17, 111])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_local_range_and_full_export(self):
        def make(path, source):
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "lavfi",
                            "-i", source, path], check=True, timeout=15)

        if b" subtitles " not in subprocess.check_output(["ffmpeg", "-v", "error", "-filters"]):
            self.skipTest("FFmpeg needs libass for captions")
        make(self.paths["v"], "color=red:s=160x90:r=100:d=0.59")
        make(self.paths["m"], "sine=f=440:d=1")
        self.paths["unused"] = self.root / "missing.mp4"
        body = request()
        job = self.jobs.start(body, self.paths, assets=self.assets)["id"]
        body["edit"]["clips"][0].update(speed=1, end=15)
        body["edit"]["captions"].clear()
        state = self.wait_for(job)
        self.assertEqual(state["status"], "done", state)
        self.assertEqual(state["progress"], 1)
        self.assertNotIn(str(self.root), json.dumps(state))
        paths = {}
        for file in state["files"]:
            name = file["name"]
            self.assertEqual(file["url"], f"exports/{job}/{name}")
            paths[name] = self.jobs.file(job, name)
        self.assertEqual(set(paths), {"cut-9x16.mp4", "cut-1x1.mp4", "plan.json", "captions.srt"})
        plan = json.loads(paths["plan.json"].read_text(encoding="utf-8"))
        self.assertEqual(plan["clips"][0]["speed"], 0.5)
        self.assertEqual(plan["clips"][0]["start"], 0.1)
        self.assertEqual(plan["clips"][0]["end"], 0.59)
        self.assertEqual(plan["range_frames"], [5, 25])
        self.assertIn("00:00:00,066 --> 00:00:00,666\nPremière\nprise",
                      paths["captions.srt"].read_text(encoding="utf-8"))
        for name in ("cut-9x16.mp4", "cut-1x1.mp4"):
            video, audio = json.loads(subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_streams", "-of", "json", paths[name]],
                timeout=10))["streams"]
            self.assertEqual((video["codec_name"], int(video["nb_frames"])), ("h264", 20))
            self.assertAlmostEqual(float(video["duration"]), 20 / 30, places=5)
            self.assertEqual((audio["codec_name"], audio["sample_rate"]), ("aac", "48000"))
        state["files"].append(dict(name="cut-9x16.mp4.render.json"))
        for name in ("../take 1.mp4", str(self.paths["m"]), "cut-9x16.mp4.render.json"):
            with self.assertRaises(KeyError):
                self.jobs.file(job, name)
        self.assertEqual(self.jobs.cancel(job)["status"], "done")

        body.update(quality="final", aspects=["1:1"], range=None)
        body["edit"].update(music=None, shorts=[])
        second = self.jobs.start(body, self.paths)["id"]
        result = self.wait_for(second)
        self.assertEqual(result["status"], "done", result)
        self.assertEqual([f["name"] for f in result["files"]], ["cut.mp4", "plan.json"])
        self.assertTrue(self.jobs.file(job, "cut-1x1.mp4").is_file())
        self.assertTrue(self.paths["v"].is_file())


if __name__ == "__main__":
    unittest.main()
