"""Edit a private project in a local browser. Print the session URL and serve until Ctrl+C."""

import argparse
import errno
import hashlib
import json
import os
import re
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from render_plan import ROOT
from studio_jobs import Jobs
from studio_project import Project, STATIC, TYPES

APP = {"index.html", "style.css", "app.mjs", "model.mjs", "timeline.mjs", "icons.svg", "player.mjs", "export.mjs"}
MIME = {**TYPES, ".html": "text/html; charset=utf-8", ".css": "text/css", ".mjs": "text/javascript",
        ".svg": "image/svg+xml", ".json": "application/json", ".srt": "text/plain; charset=utf-8"}
MAX_JSON = 2 * 1024**2
MAX_UPLOAD = 64 * 1024**3


def byte_range(value, size):
    """One inclusive byte range. Reject malformed, multiple and unsatisfiable ranges."""
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", value, re.I)
    if not match or not any(match.groups()):
        return None
    left, right = match.groups()
    if left:
        first = int(left)
        last = min(size - 1, int(right)) if right else size - 1
    else:
        first, last = max(0, size - int(right)), size - 1
    return (first, last) if first <= last else None


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def log_message(self, *args):
        # Request URLs include the private session token.
        pass

    def headers_for(self, status, mime, length, extra):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        for name, value in extra.items():
            self.send_header(name, value)
        self.end_headers()

    def reply(self, data, status=200, **extra):
        if isinstance(data, bytes):
            mime = "image/jpeg"
        else:
            mime = "application/json"
            data = json.dumps(data, allow_nan=False).encode()
        self.headers_for(status, mime, len(data), extra)
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_error(self, code, message=None, explain=None):
        self.reply({"error": message or "Invalid request"}, code)

    def stream(self, path, types=MIME):
        if not path.is_file() or path.resolve() != path:
            raise KeyError(path)
        with path.open("rb") as file:
            size = os.fstat(file.fileno()).st_size
            extra = {"Accept-Ranges": "bytes"}
            if path.name in ("plan.json", "captions.srt"):
                extra["Content-Disposition"] = f'attachment; filename="{path.name}"'
            start, length, status = 0, size, 200
            if "Range" in self.headers:
                bounds = byte_range(",".join(self.headers.get_all("Range")), size)
                if bounds is None:
                    extra["Content-Range"] = f"bytes */{size}"
                    return self.reply({"error": "Invalid byte range"}, 416, **extra)
                start, last = bounds
                length, status = last - start + 1, 206
                extra["Content-Range"] = f"bytes {start}-{last}/{size}"
            file.seek(start)
            mime = types.get(path.suffix.lower(), "application/octet-stream")
            self.headers_for(status, mime, length, extra)
            if self.command != "HEAD":
                while length:
                    block = file.read(min(length, 256 * 1024))
                    if not block:
                        break
                    self.wfile.write(block)
                    length -= len(block)

    def get(self, route):
        project, jobs = self.server.project, self.server.jobs
        if not route or route in APP:
            return self.stream(STATIC / (route or "index.html"))
        match route.split("/"):
            case ["api", "project"]:
                return self.reply(project.snapshot())
            case ["media", key]:
                return self.stream(project.path(key), TYPES)
            case ["poster", key]:
                return self.reply(project.preview(key, "poster"))
            case ["api", "peaks", key]:
                return self.reply(project.preview(key, "peaks"))
            case ["api", "jobs", job]:
                return self.reply(jobs.status(job))
            case ["exports", job, name]:
                return self.stream(jobs.file(job, name))
        raise KeyError(route)

    def post(self, route, query):
        project, jobs = self.server.project, self.server.jobs
        lengths = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(lengths) != 1 or not re.fullmatch("[0-9]{1,20}", lengths[0]):
            return self.send_error(411, "A single Content-Length is required")
        length = int(lengths[0])
        if length > (MAX_UPLOAD if route == "api/import" else MAX_JSON):
            return self.send_error(413, "File exceeds 64 GiB or edit exceeds 2 MiB")
        if route == "api/import":
            query = parse_qs(query, max_num_fields=1, errors="strict")
            if "name" not in query or not length:
                raise ValueError("Provide a filename and media")
            return self.reply(project.upload(query["name"][0], self.rfile, length))
        if length and self.headers.get_content_type() != "application/json":
            return self.send_error(415, "Expected application/json")
        data = self.rfile.read(length)
        if len(data) != length:
            raise ValueError("Incomplete request")
        body = json.loads(data) if length else {}
        if not isinstance(body, dict):
            raise ValueError("Expected a JSON object")
        match route.split("/"):
            case ["api", "save"]:
                return self.reply(project.save(body))
            case ["api", "render"]:
                paths, assets = project.sources()
                return self.reply(jobs.start(body, paths, assets=assets))
            case ["api", "jobs", job, "cancel"] if not body:
                return self.reply(jobs.cancel(job))
        raise KeyError(route)

    def dispatch(self):
        try:
            write = self.command == "POST"
            if (self.headers.get_all("Host") != [self.server.host]
                    or ((write or "Origin" in self.headers)
                        and self.headers.get_all("Origin") != ["http://" + self.server.host])
                    or (write and self.headers.get_all("X-Studio") != ["1"])):
                return self.send_error(403, "Use the original studio session")
            if not self.path.startswith(self.server.prefix):
                raise KeyError()
            route, _, query = self.path[len(self.server.prefix):].partition("?")
            return self.post(route, query) if write else self.get(route)
        except (ConnectionError, TimeoutError):
            pass  # Client closed the connection, often during a seek.
        except (KeyError, FileNotFoundError):
            self.send_error(404, "Resource missing. Check the session and source files")
        except (json.JSONDecodeError, UnicodeError, RecursionError, OverflowError):
            self.send_error(400, "Invalid input or JSON")
        except ValueError as exc:
            self.send_error(400, str(exc))
        except RuntimeError as exc:
            self.send_error(409, str(exc))
        except OSError as exc:
            if exc.errno == errno.ENOSPC:
                self.send_error(507, "Free up disk space and retry")
            else:
                self.send_error(500, "Check project permissions and media availability")

    do_GET = do_HEAD = do_POST = dispatch


class Server(ThreadingHTTPServer):
    def __init__(self, root, videos=(), port=0):
        self.project = None
        super().__init__(("127.0.0.1", port), Handler)
        try:
            self.host = f"127.0.0.1:{self.server_port}"
            self.prefix = "/" + secrets.token_urlsafe(24) + "/"
            self.url = "http://" + self.host + self.prefix
            self.jobs = Jobs(root)
            self.project = Project(root, videos)
        except BaseException:
            self.server_close()
            raise

    def server_close(self):
        super().server_close()
        if self.project is not None:
            self.jobs.close()
            self.project.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("videos", type=Path, nargs="*", help="videos in playback order")
    parser.add_argument("--project", type=Path, help="project directory to create or reopen")
    parser.add_argument("--port", type=int, default=0, help="local port, default automatic")
    args = parser.parse_args()
    videos = [(ROOT / video).resolve() for video in args.videos]
    identity = hashlib.sha256(b"\0".join(map(os.fsencode, videos))).hexdigest()[:16]
    root = ROOT / args.project if args.project else ROOT / ".reel-studio" / (identity if videos else "demo")
    try:
        with Server(root, videos, args.port) as server:
            print(server.url, flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, RuntimeError, OverflowError) as exc:
        sys.exit(f"error: {exc}")


if __name__ == "__main__":
    main()
