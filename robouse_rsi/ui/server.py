from __future__ import annotations

import base64
import gzip
import hashlib
import json
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from robouse_rsi.evaluation.records.live import LiveExperiments, llm_window
from robouse_rsi.evaluation.records.method_state import method_state
from robouse_rsi.evaluation.records.training_records import dataset_cell
from robouse_rsi.ui.views.capabilities import capabilities
from robouse_rsi.ui.views.conversations import conversations
from robouse_rsi.ui.views.presentation import EventPresentation
from robouse_rsi.ui.views.research import ResearchCampaigns
from robouse_rsi.ui.views.thumbnails import episode_thumbnail

STATIC = Path(__file__).with_name("static")
VIEWER_FILES = {
    "index.html",
    "app.js",
    "style.css",
    "records.js",
    "roles.js",
    "live.js",
    "launcher.js",
}
VIEWER_ROUTES = {
    prefix + name: STATIC / "ui5" / name for prefix in ("/", "/ui5/") for name in VIEWER_FILES
}
VIEWER_ROUTES.update(dict.fromkeys(("/", "/ui5/"), STATIC / "ui5/index.html"))


def _is_loopback_host(host):
    """Accept a loopback authority independently of an SSH tunnel's local port."""
    if not isinstance(host, str):
        return False
    match = re.fullmatch(
        r"(?:127\.0\.0\.1|localhost|\[::1\])(?::([0-9]{1,5}))?", host, re.IGNORECASE | re.ASCII
    )
    return bool(match and (match[1] is None or 1 <= int(match[1]) <= 65535))


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, root, port=8765, *, launcher=None, allow_editor_embedding=False):
        if allow_editor_embedding and launcher is not None:
            raise ValueError("Editor embedding is available only in read-only mode")
        self.experiments = LiveExperiments(root)
        self.launcher = launcher
        self.allow_editor_embedding = allow_editor_embedding
        self._thumbnail_cache = {}
        super().__init__(("127.0.0.1", port), DashboardHandler)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}"


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "RoboUse-RSI"

    def log_message(self, format, *args):
        pass  # Polls are not experiment logs; keep the launching terminal quiet.

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        ancestors = (
            "'self' vscode-webview: vscode-file://vscode-app"
            if self.server.allow_editor_embedding
            else "'none'"
        )
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' blob:; style-src 'self'; "
            f"script-src 'self'; object-src 'none'; frame-ancestors {ancestors}",
        )
        super().end_headers()

    def json_response(self, value, status=200):
        body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
        encodings = {}
        for entry in self.headers.get("Accept-Encoding", "").split(","):
            name, *parameters = entry.strip().lower().split(";")
            quality = 1.0
            for parameter in parameters:
                key, _, raw = parameter.strip().partition("=")
                if key == "q":
                    try:
                        quality = float(raw)
                    except ValueError:
                        quality = 0.0
            encodings[name] = quality
        compressed = None
        if len(body) >= 1024 and 0 < encodings.get("gzip", encodings.get("*", 0)) <= 1:
            candidate = gzip.compress(body, compresslevel=1)
            if len(candidate) < len(body):
                compressed = candidate
                body = candidate
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Vary", "Accept-Encoding")
        if compressed is not None:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            self.dispatch()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except FileNotFoundError:
            self.json_response({"error": "File not found"}, 404)
        except (ValueError, OSError) as exc:
            self.json_response({"error": str(exc)}, 400)

    def do_POST(self):
        if self.server.launcher is None:
            self.json_response({"error": "This interface is read-only"}, 405)
            return
        host = self.headers.get("Host")
        if (
            host
            not in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            or self.headers.get("Origin") != f"http://{host}"
            or self.headers.get("Content-Type") != "application/json"
        ):
            self.json_response({"error": "Same-origin JSON request required"}, 403)
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 4096:
                raise ValueError("Invalid request size")
            payload = json.loads(self.rfile.read(size))
            if self.path == "/api/experiments/start":
                result = self.server.launcher.start(payload["id"])
            elif self.path == "/api/experiments/cancel":
                result = self.server.launcher.cancel()
            else:
                self.json_response({"error": "Unknown endpoint"}, 404)
                return
            self.json_response(result)
        except (ValueError, KeyError, TypeError) as exc:
            self.json_response({"error": str(exc)}, 400)

    def dispatch(self):
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or not _is_loopback_host(hosts[0]):
            self.json_response({"error": "Local access only"}, 403)
            return
        url = urlsplit(self.path)
        params = parse_qs(url.query)

        def get(name, default=None):
            return params.get(name, [default])[0]

        store = self.server.experiments
        if url.path == "/api/experiments":
            self.json_response(self.server.launcher.view() if self.server.launcher else None)
        elif url.path == "/api/runs":
            self.json_response(store.discover())
        elif url.path == "/api/research":
            research = ResearchCampaigns(store.root)
            self.json_response(
                research.detail(get("campaign")) if get("campaign") else research.discover()
            )
        elif url.path == "/api/capabilities":
            root, manifest = store.run(get("run", "."))
            self.json_response(capabilities(root, manifest, get("episode")))
        elif url.path == "/api/events":
            self.send_events(store, get)
        elif url.path == "/api/llm":
            self.send_conversations(store, get)
        elif url.path == "/api/media":
            self.json_response({"files": store.media(get("run", "."))})
        elif url.path == "/api/thumbnail":
            self.send_thumbnail(store, get)
        elif url.path == "/api/robot-image":
            self.send_robot_image(store, get)
        elif url.path == "/api/image":
            self.send_attachment_image(store, get)
        elif url.path == "/api/file":
            self.send_file(store.attachment(get("run", "."), get("path", "")))
        elif url.path in VIEWER_ROUTES:
            self.send_file(VIEWER_ROUTES[url.path])
        else:
            self.json_response({"error": "Not found"}, 404)

    def send_events(self, store, get):
        # Start with a small page for the first image, then fill history with
        # larger bounded batches instead of rescanning for every 150 rows.
        limit = 600 if get("batch") == "history" else 150
        snapshot = store.snapshot(get("run", "."), get("episode"), get("cursor"), limit=limit)
        root, _ = store.run(get("run", "."))
        event_sources = snapshot.pop("event_sources", {})
        run_dir = snapshot.get("run_dir") or str(root)
        presenter = EventPresentation(root)
        views = {}
        for row in snapshot["events"]:
            try:
                view = presenter.describe(row)
            except (OSError, ValueError, TypeError, KeyError) as exc:
                view = {
                    "title": "Event preview unavailable",
                    "summary": str(exc),
                    "status": "Read error",
                    "images": [],
                }
            rel_path = event_sources.get(row["event_id"])
            log_path = str((root / rel_path).resolve()) if rel_path else None
            raw_evidence_dir = row.get("data", {}).get("evidence_dir")
            view["source"] = {
                "log_path": log_path,
                "relative_path": rel_path,
                "run_dir": run_dir,
                "evidence_dir": raw_evidence_dir or run_dir,
            }
            views[row["event_id"]] = view
        snapshot["presentations"] = views
        snapshot["method_state"] = method_state(root, snapshot["manifest"], get("episode"))
        self.json_response(snapshot)

    def send_thumbnail(self, store, get):
        key = get("run", ".")
        episode = get("episode")
        root, manifest = store.run(key)
        cache_key = (str(root), manifest["run_id"], episode or "")
        cached = self.server._thumbnail_cache.get(cache_key)
        if cached is not None:
            raw, mime = cached
            self.send_image(raw, mime)
            return
        raw, mime = episode_thumbnail(root, manifest, episode)
        if len(raw) > 64 * 1024:
            try:
                from io import BytesIO

                from PIL import Image

                with Image.open(BytesIO(raw)) as image:
                    if image.width * image.height > 16_000_000:
                        raise ValueError("Thumbnail image too large")
                    image.thumbnail((160, 120))
                    buf = BytesIO()
                    image.convert("RGB").save(buf, "JPEG", quality=75)
                    raw, mime = buf.getvalue(), "image/jpeg"
            except ImportError:
                pass  # The minimal viewer can still serve the recorded raster.
            except Image.DecompressionBombError as exc:
                raise ValueError("Thumbnail image too large") from exc
        if len(raw) <= 64 * 1024:
            if len(self.server._thumbnail_cache) >= 256:
                self.server._thumbnail_cache.clear()
            self.server._thumbnail_cache[cache_key] = (raw, mime)
        self.send_image(raw, mime)

    def send_conversations(self, store, get):
        snapshot = llm_window(store, get("run", "."), get("episode"), get("cursor"))
        if snapshot.get("unchanged"):
            self.json_response(snapshot)
        else:
            root, _ = store.run(get("run", "."))
            result = conversations(
                snapshot.pop("events"), EventPresentation(root), snapshot["execution"]
            )
            result["errors"] += snapshot.pop("errors")
            self.json_response({**snapshot, **result})

    def send_robot_image(self, store, get):
        root, _ = store.run(get("run", "."))
        feature = get("feature", "")
        if not feature.startswith("observation.images."):
            raise ValueError("Not a robot camera feature")
        value = dataset_cell(
            root,
            {
                "robot_ref": get("dataset", ""),
                "frame": int(get("frame", "-1")),
                "feature": feature,
            },
        )
        raw = value.get("bytes") if isinstance(value, dict) else None
        if (
            not isinstance(raw, bytes)
            or len(raw) > 16 * 1024 * 1024
            or not raw.startswith(b"\x89PNG\r\n\x1a\n")
        ):
            raise ValueError("Invalid robot image")
        self.send_image(raw, "image/png")

    def send_attachment_image(self, store, get):
        path = store.attachment(get("run", "."), get("path", ""))
        with path.open("rb") as stream:
            raw = stream.read(16 * 1024 * 1024 + 1)
        if len(raw) > 16 * 1024 * 1024:
            raise ValueError("Image exceeds 16 MiB")
        if hashlib.sha256(raw).hexdigest() != get("sha256"):
            raise ValueError("Image digest mismatch")
        encoding = get("encoding", "raster")
        if encoding not in {"raster", "base64"}:
            raise ValueError("Unsupported image encoding")
        if encoding == "base64":
            raw = base64.b64decode(raw, validate=True)
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif raw.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            raise ValueError("Unsupported raster image")
        self.send_image(raw, mime)

    def send_image(self, raw, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def send_file(self, path):
        with path.open("rb") as stream:
            size = path.stat().st_size
            start = 0
            end = size - 1
            status = 200
            requested = self.headers.get("Range")
            if requested:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", requested)
                if not match or not any(match.groups()):
                    self.json_response({"error": "Invalid byte range"}, 416)
                    return
                left, right = match.groups()
                start = int(left) if left else max(0, size - int(right))
                end = min(int(right), size - 1) if left and right else size - 1
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
            mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            # Data URLs are saved as .bin; recognize only safe raster signatures for inline previews.
            if path.suffix == ".bin":
                header = stream.read(16)
                if header.startswith(b"\x89PNG\r\n\x1a\n"):
                    mime = "image/png"
                elif header.startswith(b"\xff\xd8\xff"):
                    mime = "image/jpeg"
                elif header.startswith(b"RIFF") and header[8:12] == b"WEBP":
                    mime = "image/webp"
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(max(0, end - start + 1)))
            self.send_header("Accept-Ranges", "bytes")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            if mime == "application/octet-stream":
                self.send_header("Content-Disposition", "attachment")
            self.end_headers()
            stream.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                block = stream.read(min(65536, remaining))
                if not block:
                    break
                self.wfile.write(block)
                remaining -= len(block)


def serve(root, port=8765, *, launcher=None, allow_editor_embedding=False):
    with DashboardServer(
        root, port, launcher=launcher, allow_editor_embedding=allow_editor_embedding
    ) as server:
        print(
            f"RoboUse-RSI experiment workspace: {server.url}\nRecording directory: {server.experiments.root}\n"
            + (
                "Ctrl+C closes the workspace and stops experiments launched by it."
                if launcher
                else "Ctrl+C closes the workspace. Experiments continue running."
            ),
            flush=True,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if launcher is not None:
                launcher.close()
