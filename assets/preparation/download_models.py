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
from collections.abc import Callable
from pathlib import Path

from robouse_rsi.utils.paths import PROJECT_ROOT

ROOT = PROJECT_ROOT
MODELS = [
    ("zekaili/pi05_robodojo_step50000", "pi05-robodojo-step50000"),
    ("OpenWAM/OpenWAM-Alpha-Sim-RoboDojo", "OpenWAM-Alpha-Sim-RoboDojo"),
]
CHUNK = 64 * 1024 * 1024


def _verify_file(path, item):
    if not path.is_file() or path.stat().st_size != item["size"]:
        return False
    lfs = item.get("lfs")
    digest = hashlib.sha256() if lfs else hashlib.sha1()
    if not lfs:
        digest.update(f"blob {item['size']}\0".encode())
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    expected_digest = lfs["sha256"] if lfs else item["blobId"]
    return digest.hexdigest() == expected_digest


def run_from_options(args):
    for key in list(os.environ):
        if key.lower().endswith("_proxy"):
            os.environ.pop(key)
    os.environ.update(HF_ENDPOINT="https://hf-mirror.com", HF_HUB_DISABLE_XET="1")

    class Connection(http.client.HTTPSConnection):
        def __init__(self, *connection_args, **connection_options):
            if args.source_address:
                connection_options["source_address"] = (args.source_address, 0)
            super().__init__(*connection_args, **connection_options)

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
            with request("https://hf-mirror.com/api/models/" + repo + "?blobs=true") as response:
                meta = json.load(response)
            manifest.write_text(json.dumps(meta, indent=2))
        revision = meta["sha"]
        print(f"REPO {repo} revision={revision}", flush=True)
        for item in sorted(meta["siblings"], key=lambda item: item["size"]):
            _download_file(
                open_request=request,
                verify_file=_verify_file,
                download_dir=target,
                repo_id=repo,
                revision=revision,
                model_name=name,
                file_info=item,
                workers=args.workers,
            )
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


def _prepare_destination(
    download_dir: Path,
    file_info: dict,
    verify_file: Callable[[Path, dict], bool],
) -> Path | None:
    """Return a safe destination, or None if the file is already verified."""
    relative_path = Path(file_info["rfilename"])
    if relative_path.is_absolute() or ".." in relative_path.parts:
        raise ValueError("Unsafe remote filename")

    destination = download_dir / relative_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    if verify_file(destination, file_info):
        print(f"VERIFIED existing {relative_path}", flush=True)
        return None
    if destination.exists():
        raise RuntimeError(f"Existing file does not match manifest: {destination}")
    return destination


def _assemble_file(
    part_paths: list[Path],
    destination: Path,
    file_info: dict,
    verify_file: Callable[[Path, dict], bool],
) -> None:
    """Publish the assembled file only after verification; retain parts on failure."""
    relative_path = Path(file_info["rfilename"])
    assembling_path = destination.with_name(destination.name + ".assembling")
    print(f"ASSEMBLE AND VERIFY {relative_path}", flush=True)
    with assembling_path.open("wb") as output_file:
        for part_path in part_paths:
            with part_path.open("rb") as part_file:
                shutil.copyfileobj(part_file, output_file, 8 * 1024 * 1024)
    if not verify_file(assembling_path, file_info):
        raise RuntimeError(f"Hash mismatch: {relative_path}; parts retained for inspection")
    assembling_path.replace(destination)
    for part_path in part_paths:
        part_path.unlink()


def _download_file(
    open_request: Callable[[str, dict[str, str]], http.client.HTTPResponse],
    verify_file: Callable[[Path, dict], bool],
    download_dir: Path,
    repo_id: str,
    revision: str,
    model_name: str,
    file_info: dict,
    workers: int,
) -> None:
    """Download one manifest entry using resumable chunks and final hash verification.

    file_info supplies rfilename, size in bytes, and hash metadata for verify_file.
    open_request returns an HTTP response owned and closed by the caller.
    """
    destination = _prepare_destination(download_dir, file_info, verify_file)
    if destination is None:
        return

    relative_path = Path(file_info["rfilename"])
    file_size = file_info["size"]
    encoded_path = urllib.parse.quote(relative_path.as_posix())
    download_url = f"https://hf-mirror.com/{repo_id}/resolve/{revision}/{encoded_path}"
    parts_dir = download_dir / ".download-parts" / relative_path
    parts_dir.mkdir(parents=True, exist_ok=True)

    started_at = time.monotonic()
    completed_bytes = 0
    last_report_at = 0.0
    progress_lock = threading.Lock()

    def report_progress(part_size: int) -> None:
        nonlocal completed_bytes, last_report_at
        with progress_lock:
            completed_bytes += part_size
            elapsed = time.monotonic() - started_at
            if elapsed - last_report_at > 15 or completed_bytes == file_size:
                speed_mbps = completed_bytes / max(elapsed, 1) / 1e6
                print(
                    f"PROGRESS {model_name}/{relative_path} "
                    f"{completed_bytes / 1e9:.2f}/{file_size / 1e9:.2f} GB "
                    f"{speed_mbps:.1f} MB/s",
                    flush=True,
                )
                last_report_at = elapsed

    def download_piece(byte_range: tuple[int, int]) -> Path:
        start_byte, end_byte = byte_range
        part_size = end_byte - start_byte + 1
        part_path = parts_dir / str(start_byte)
        if not (part_path.exists() and part_path.stat().st_size == part_size):
            partial_path = part_path.with_suffix(".incomplete")
            for attempt in range(1, 7):
                try:
                    offset = partial_path.stat().st_size if partial_path.exists() else 0
                    if offset > part_size:
                        raise RuntimeError("Partial file exceeds requested range")
                    if offset == part_size:
                        partial_path.replace(part_path)
                        break
                    resume_start = start_byte + offset
                    use_range = file_size > CHUNK or offset > 0
                    headers = {"Range": f"bytes={resume_start}-{end_byte}"} if use_range else {}
                    with open_request(
                        download_url + f"?download=true&part={resume_start}&retry={attempt}",
                        headers,
                    ) as response:
                        if use_range:
                            expected_range = f"bytes {resume_start}-{end_byte}/{file_size}"
                            if (
                                response.status != 206
                                or response.headers.get("Content-Range") != expected_range
                            ):
                                raise RuntimeError("Server did not honor requested byte range")
                        with partial_path.open("ab" if offset else "wb") as output_file:
                            remaining = part_size - offset
                            while remaining:
                                block = response.read(min(1024 * 1024, remaining))
                                if not block:
                                    raise OSError("Incomplete response")
                                output_file.write(block)
                                remaining -= len(block)
                    partial_path.replace(part_path)
                    break
                except Exception as exc:
                    print(
                        f"RETRY {relative_path} offset={start_byte} "
                        f"attempt={attempt}: {type(exc).__name__}",
                        flush=True,
                    )
                    if attempt == 6:
                        raise
                    time.sleep(min(2**attempt, 20))
        report_progress(part_size)
        return part_path

    byte_ranges = [
        (start_byte, min(start_byte + CHUNK, file_size) - 1)
        for start_byte in range(0, file_size, CHUNK)
    ]
    if file_size == 0:
        destination.touch()
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            part_paths = list(executor.map(download_piece, byte_ranges))
        _assemble_file(part_paths, destination, file_info, verify_file)
        parts_dir.rmdir()
    print(f"VERIFIED {relative_path}", flush=True)
