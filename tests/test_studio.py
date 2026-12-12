"""Exercise a real loopback session, including seek, upload and recovery."""

import http.client
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import studio


@unittest.skipUnless(shutil.which("ffprobe") and shutil.which("ffmpeg"), "requires FFmpeg")
class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.source = Path(temp.name) / "original.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=s=160x90:r=24:d=1", "-c:v", "mpeg4", str(cls.source)],
                       check=True)
        track = cls.source.with_suffix(".wav")
        with wave.open(str(track), "wb") as f:
            f.setparams((1, 2, 8000, 0, "NONE", ""))
            for amplitude in (0, 4000, 16000):
                period = b"".join(x.to_bytes(2, "little", signed=True)
                                  for x in (0, amplitude, 0, -amplitude))
                f.writeframes(period * 1000)
        cls.audio = track.read_bytes()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.video = self.root / "my clip.mp4"
        shutil.copyfile(self.source, self.video)
        self.project = self.root / "private"
        self.start(self.video)
        self.addCleanup(self.stop)

    def start(self, *videos):
        self.server = studio.Server(self.project, videos)
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.02,))
        self.thread.start()
        self.origin = "http://127.0.0.1:" + str(self.server.server_port)
        self.prefix = self.server.url.removeprefix(self.origin)
        self.assertTrue(self.prefix.startswith("/") and self.prefix.endswith("/"))
        self.assertGreater(len(self.prefix), 24)

    def stop(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def request(self, path, data=None, status=200, headers=None, method=None, truncate=False):
        httpc = http.client.HTTPConnection(*self.server.server_address, timeout=10)
        self.addCleanup(httpc.close)
        fields = {}
        if data is not None:
            fields = {"Origin": self.origin, "X-Studio": "1"}
            if not isinstance(data, bytes):
                data = json.dumps(data).encode()
                fields["Content-Type"] = "application/json"
        fields.update(headers or {})
        route = path if path.startswith("/") else self.prefix + path
        httpc.request(method or ("GET" if data is None else "POST"), route, data, fields)
        if truncate:
            httpc.sock.shutdown(socket.SHUT_WR)
        response = httpc.getresponse()
        body = response.read()
        self.assertEqual(response.status, status, (path, body[:250]))
        if (response.headers.get_content_type() == "application/json" and body
                and "Content-Disposition" not in response.headers):
            self.assertNotIn(str(self.root).encode(), body)
            body = json.loads(body)
        if status >= 400:
            self.assertIn("error", body)
        return body, response.headers

    def api(self, path="project", *args, **kwargs):
        return self.request("api/" + path, *args, **kwargs)[0]

    def test_explicit_video_and_seek(self):
        state = self.api()
        asset, = state["assets"]
        self.assertEqual((asset["name"], asset["kind"], asset["frames"],
                          asset["width"], asset["height"], asset["audio"]),
                         (self.video.name, "video", 30, 160, 90, False))
        clip, = state["edit"]["clips"]
        self.assertEqual((clip["asset"], clip["start"], clip["end"]), (asset["id"], 0, 30))
        route = "media/" + asset["id"]
        original = self.video.read_bytes()
        size = len(original)
        for spec, start, end in (("0-0", 0, 1), ("10-31", 10, 32), ("129-", 129, size),
                                 ("-32", size-32, size), ("555-999999", 555, size)):
            data, headers = self.request(route, status=206, headers={"Range": "bytes=" + spec})
            self.assertEqual(data, original[start:end])
            self.assertEqual(headers["Content-Range"], f"bytes {start}-{end-1}/{size}")
            self.assertEqual(int(headers["Content-Length"]), end-start)
        for bad in ("1", "bytes=", "bytes=3-1", "bytes=-", "bytes=-0", f"bytes={size}-",
                    "bytes=0-1,3-4", "bytes=+1-2", "rows=0-3", "bytes= -9"):
            _, headers = self.request(route, status=416, headers={"Range": bad})
            self.assertEqual(headers["Content-Range"], f"bytes */{size}")
        body, headers = self.request(route, method="HEAD")
        self.assertEqual((body, headers["Accept-Ranges"], headers["Content-Type"],
                          int(headers["Content-Length"])), (b"", "bytes", "video/mp4", size))
        self.assertEqual(self.request(route)[0], original)

    def test_save_reopen_conflict_and_failed_write(self):
        state = self.api()
        save = {"revision": state["revision"], "edit": state["edit"]}
        save["edit"]["name"] = "New title"
        self.assertEqual(self.api("save", save), {"revision": state["revision"] + 1})
        self.api("save", save, 409)
        current = self.api()
        self.assertEqual(current["edit"], save["edit"])
        save["revision"] = current["revision"]
        save["edit"]["name"] = "Not saved"
        with patch("os.replace", side_effect=OSError(str(self.root))):
            self.api("save", save, 500)
        self.assertEqual(self.api(), current)
        save["edit"]["clips"][0]["asset"] = "../file.mp4"
        self.api("save", save, 400)
        self.stop()
        self.start()
        self.assertEqual(self.api(), current)
        self.assertEqual(self.source.read_bytes(), self.video.read_bytes())

    def test_project_lock_and_unrelated_data(self):
        with self.assertRaisesRegex(RuntimeError, "already open"):
            studio.Server(self.project)
        other = self.root / "other"
        other.mkdir()
        file = other / "project.json"
        file.write_text('{"other":"data"}')
        with self.assertRaises(ValueError):
            studio.Server(other)
        self.assertEqual(file.read_text(), '{"other":"data"}')

    def test_demo_duplicate_import_and_finished_export(self):
        self.stop()
        self.project = self.root / "demo"
        self.start()
        state = self.api()
        edit = state["edit"]
        self.assertEqual((edit["name"], edit["aspect"], edit["musicDb"]), ("Golden hour", "16:9", -6))
        dawn, dusk, tide = state["assets"]
        self.assertEqual([c["asset"] for c in edit["clips"]], [dawn["id"], dusk["id"]])
        self.assertEqual(edit["music"], tide["id"])
        copy = self.api("import?name=dawn.mp4", self.request("media/" + dawn["id"])[0])["asset"]
        self.assertEqual(copy["name"], dawn["name"])
        self.assertNotEqual(copy["id"], dawn["id"])
        job = self.api("render", dict(edit=edit, quality="draft", aspects=["16:9"], range=[0, 6]))
        url = "jobs/" + job["id"]
        deadline = time.monotonic() + 30
        while (result := self.api(url))["status"] in ("queued", "running"):
            self.assertFalse(result["files"])
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        self.assertEqual(result["status"], "done", result["error"])
        files = {item["name"]:item["url"] for item in result["files"]}
        data, _ = self.request(files["cut.mp4"], headers={"Range": "bytes=0-7"}, status=206)
        self.assertEqual(data[4:], b"ftyp")
        _, headers = self.request(files["plan.json"])
        self.assertIn("attachment", headers["Content-Disposition"])
        self.request(files["cut.mp4"] + ".render.json", status=404)

    def test_access_control_and_fixed_assets(self):
        for path in ("/api/project", "/media/source", "project.json", "studio.py",
                     "media/../studio.py", "media/%2e%2e", "exports/id/../file",
                     "exports/id/plan.json", "poster/unknown", "api/jobs/unknown"):
            self.request(path, status=404)
        self.api(headers={"Host": "example.org"}, status=403)
        self.api(headers={"Origin": "https://example.org"}, status=403)
        for bad in ({"Host": "localhost"}, {"Origin": ""}, {"Origin": "https://example.org"},
                    {"X-Studio": ""}):
            self.api("save", {}, 403, headers=bad)
        self.api("save", {}, 415, headers={"Content-Type": "text/plain"})
        self.api("save", b"bad", 400, headers={"Content-Type": "application/json"})
        self.api("save", {}, 413, headers={"Content-Length": "999999999"})
        with patch.object(studio, "STATIC", self.root):
            (self.root / "index.html").write_text("test", encoding="utf-8")
            (self.root / "app.mjs").write_text("export {}", encoding="utf-8")
            self.assertEqual(self.request("")[0], b"test")
            self.assertIn("javascript", self.request("app.mjs")[1]["Content-Type"])
            self.request(quote(self.video.name), status=404)

    def test_import_recovery_and_persistence(self):
        before = self.api()
        route = "import?name=" + quote("music & sky.wav")
        self.api(route, b"garbage", 400)
        self.api("import?name=..%2Fmusic.wav", self.audio, 400)
        self.api(route, b"x", 413, headers={"Content-Length": "1000000000000"})
        self.api(route, self.audio[:100], 400,
                 headers={"Content-Length": str(len(self.audio))}, truncate=True)
        self.assertEqual(self.api(), before)
        self.assertFalse(list((self.project / "imports").glob("*")))
        track = self.api(route, self.audio)["asset"]
        self.assertEqual((track["kind"], track["name"], track["frames"]),
                         ("audio", "music & sky.wav", 45))
        self.assertEqual(self.api()["revision"], before["revision"])
        self.stop()
        self.start()
        self.assertEqual(self.api()["assets"], before["assets"] + [track])
        self.assertEqual(self.request("media/" + track["id"])[0], self.audio)
        self.request("poster/" + track["id"], status=404)

    def test_posters_and_real_normalized_peaks(self):
        video, = self.api()["assets"]
        self.api("peaks/" + video["id"], status=404)
        track = self.api("import?name=sound.wav", self.audio)["asset"]
        peaks = self.api("peaks/" + track["id"])["peaks"]
        self.assertTrue(10 < len(peaks) <= 1024)
        self.assertEqual((min(peaks), max(peaks)), (0, 1))
        self.assertEqual(peaks[0], 0)
        self.assertAlmostEqual(peaks[len(peaks)//2], 0.25, delta=0.03)
        self.assertGreater(peaks[-10], 0.9)
        route = "poster/" + video["id"]
        image, headers = self.request(route)
        self.assertTrue(image.startswith(b"\xff\xd8"))
        self.assertEqual(headers["Content-Type"], "image/jpeg")
        with patch("subprocess.run", side_effect=AssertionError("reran ffmpeg")):
            self.assertEqual(self.request(route)[0], image)
            self.assertEqual(self.api("peaks/" + track["id"])["peaks"], peaks)
        self.video.write_bytes(b"unreadable")
        self.request(route, status=400)
        self.video.unlink()
        self.request("media/" + video["id"], status=404)
        if hasattr(Path, "symlink_to") and sys.platform != "win32":
            self.video.symlink_to(self.project / "project.json")
            self.request("media/" + video["id"], status=404)
