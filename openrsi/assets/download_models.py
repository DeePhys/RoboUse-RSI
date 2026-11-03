#!/usr/bin/env python3
"""Download pinned RoboDojo weights through HF mirror, with no proxy usage.

Run again to resume. All HTTP connections bind to --source-address, including
mirror CDN redirects. No Hugging Face token or VPN proxy is used.
"""

import concurrent.futures
import hashlib
import http.client
import json
import os
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from openrsi.utils.paths import PROJECT_ROOT

ROOT = PROJECT_ROOT
MODELS = [
    ("zekaili/pi05_robodojo_step50000", "pi05-robodojo-step50000"),
    ("OpenWAM/OpenWAM-Alpha-Sim-RoboDojo", "OpenWAM-Alpha-Sim-RoboDojo"),
]
CHUNK = 64 * 1024 * 1024


def run_from_options(args):
    for key in list(os.environ):
        if key.lower().endswith("_proxy"):
            os.environ.pop(key)
    os.environ.update(HF_ENDPOINT="https://hf-mirror.com", HF_HUB_DISABLE_XET="1")

    class Connection(http.client.HTTPSConnection):
        def __init__(self, *a, **kw):
            if args.source_address:
                kw["source_address"] = (args.source_address, 0)
            super().__init__(*a, **kw)

    class Handler(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(
                Connection, req, context=self._context, check_hostname=self._check_hostname
            )

    def request(url, headers=None):
        if not url.startswith("https://"):
            raise ValueError("HTTPS required")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Handler())
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
        return opener.open(req, timeout=45)

    def verify(path, item):
        if not path.is_file() or path.stat().st_size != item["size"]:
            return False
        lfs = item.get("lfs")
        h = hashlib.sha256() if lfs else hashlib.sha1()
        if not lfs:
            h.update(f"blob {item['size']}\0".encode())
        with path.open("rb") as f:
            for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
                h.update(block)
        return h.hexdigest() == (lfs["sha256"] if lfs else item["blobId"])

    print(
        f"DIRECT ONLY source={args.source_address} endpoint=https://hf-mirror.com workers={args.workers}",
        flush=True,
    )
    for repo, name in MODELS:
        if args.model != "all" and (name.startswith("pi05") != (args.model == "pi05")):
            continue
        target = ROOT / "data/checkpoints" / name
        target.mkdir(parents=True, exist_ok=True)
        manifest = target / "download-manifest.json"
        if manifest.exists():
            meta = json.loads(manifest.read_text())
            if meta["id"] != repo:
                raise ValueError("Manifest repository mismatch")
        else:
            with request("https://hf-mirror.com/api/models/" + repo + "?blobs=true") as r:
                meta = json.load(r)
            manifest.write_text(json.dumps(meta, indent=2))
        revision = meta["sha"]
        print(f"REPO {repo} revision={revision}", flush=True)
        for item in sorted(meta["siblings"], key=lambda x: x["size"]):
            relative = Path(item["rfilename"])
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Unsafe remote filename")
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if verify(destination, item):
                print(f"VERIFIED existing {relative}", flush=True)
                continue
            if destination.exists():
                raise RuntimeError(f"Existing file does not match manifest: {destination}")
            size = item["size"]
            url = f"https://hf-mirror.com/{repo}/resolve/{revision}/" + urllib.parse.quote(
                relative.as_posix()
            )
            parts = target / ".download-parts" / relative
            parts.mkdir(parents=True, exist_ok=True)
            started = time.monotonic()
            completed = 0
            lock = threading.Lock()
            last_report = [0.0]

            def download_piece(bounds):
                nonlocal completed
                start, end = bounds
                expected = end - start + 1
                piece = parts / str(start)
                if not (piece.exists() and piece.stat().st_size == expected):
                    temporary = piece.with_suffix(".incomplete")
                    for attempt in range(1, 7):
                        try:
                            offset = temporary.stat().st_size if temporary.exists() else 0
                            if offset > expected:
                                raise RuntimeError("Partial file exceeds requested range")
                            if offset == expected:
                                temporary.replace(piece)
                                break
                            resume_start = start + offset
                            ranged = size > CHUNK or offset > 0
                            headers = {"Range": f"bytes={resume_start}-{end}"} if ranged else {}
                            with request(
                                url + f"?download=true&part={resume_start}&retry={attempt}", headers
                            ) as r:
                                if ranged:
                                    want = f"bytes {resume_start}-{end}/{size}"
                                    if r.status != 206 or r.headers.get("Content-Range") != want:
                                        raise RuntimeError(
                                            "Server did not honor requested byte range"
                                        )
                                with temporary.open("ab" if offset else "wb") as f:
                                    remaining = expected - offset
                                    while remaining:
                                        block = r.read(min(1024 * 1024, remaining))
                                        if not block:
                                            raise IOError("Incomplete response")
                                        f.write(block)
                                        remaining -= len(block)
                            temporary.replace(piece)
                            break
                        except Exception as exc:
                            print(
                                f"RETRY {relative} offset={start} attempt={attempt}: {type(exc).__name__}",
                                flush=True,
                            )
                            if attempt == 6:
                                raise
                            time.sleep(min(2**attempt, 20))
                with lock:
                    completed += expected
                    elapsed = time.monotonic() - started
                    if elapsed - last_report[0] > 15 or completed == size:
                        print(
                            f"PROGRESS {name}/{relative} {completed / 1e9:.2f}/{size / 1e9:.2f} GB {completed / max(elapsed, 1) / 1e6:.1f} MB/s",
                            flush=True,
                        )
                        last_report[0] = elapsed
                return piece

            ranges = [(s, min(s + CHUNK, size) - 1) for s in range(0, size, CHUNK)]
            if size == 0:
                destination.touch()
            else:
                with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
                    downloaded = list(executor.map(download_piece, ranges))
                assembling = destination.with_name(destination.name + ".assembling")
                print(f"ASSEMBLE AND VERIFY {relative}", flush=True)
                with assembling.open("wb") as f:
                    for piece in downloaded:
                        with piece.open("rb") as part:
                            shutil.copyfileobj(part, f, 8 * 1024 * 1024)
                if not verify(assembling, item):
                    raise RuntimeError(f"Hash mismatch: {relative}; parts retained for inspection")
                assembling.replace(destination)
                for piece in downloaded:
                    piece.unlink()
                parts.rmdir()
            print(f"VERIFIED {relative}", flush=True)
        (target / "download-complete.json").write_text(
            json.dumps(
                {
                    "repo_id": repo,
                    "revision": revision,
                    "endpoint": "https://hf-mirror.com",
                    "source_address": args.source_address,
                    "proxy": False,
                    "files": len(meta["siblings"]),
                    "bytes": sum(x["size"] for x in meta["siblings"]),
                    "verification": "SHA-256 for LFS files; Git blob SHA-1 for other files",
                },
                indent=2,
            )
        )
        print(f"COMPLETE {target}", flush=True)
    print("ALL DOWNLOADS VERIFIED", flush=True)
