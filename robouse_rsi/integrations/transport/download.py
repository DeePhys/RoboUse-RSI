"""Resumable public artifact download with explicit proxy policy and hash checks."""

import hashlib
import os
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests


def download_file(url, destination, *, size, sha256=None, allow_proxy=False, retries=6):
    if urlsplit(url).scheme != "https":
        raise ValueError("Artifact URL must use HTTPS")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".partial")

    def digest(path):
        value = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
                value.update(block)
        return value.hexdigest()

    def verify(path):
        if path.stat().st_size != size:
            raise ValueError("Artifact size mismatch")
        value = digest(path)
        if sha256 and value != sha256:
            raise ValueError("Artifact SHA256 mismatch")
        return value

    if destination.exists():
        return {
            "path": str(destination),
            "size": size,
            "sha256": verify(destination),
            "cached": True,
        }
    with requests.Session() as session:
        session.trust_env = allow_proxy
        for attempt in range(retries):
            try:
                offset = partial.stat().st_size if partial.exists() else 0
                if offset > size:
                    raise ValueError("Partial artifact is larger than expected")
                if offset < size:
                    with session.get(
                        url,
                        headers={"Range": f"bytes={offset}-"} if offset else {},
                        stream=True,
                        timeout=(30, 90),
                    ) as response:
                        response.raise_for_status()
                        if response.status_code == 206:
                            if not response.headers.get("Content-Range", "").startswith(
                                f"bytes {offset}-"
                            ):
                                raise ValueError("Unexpected download range")
                        elif offset:
                            offset = 0  # Server ignored Range; restart rather than append.
                        with partial.open("ab" if offset else "wb") as stream:
                            for block in response.iter_content(4 * 1024 * 1024):
                                stream.write(block)
                                if stream.tell() > size:
                                    raise ValueError("Download exceeds declared size")
                value = verify(partial)
                os.replace(partial, destination)
                return {"path": str(destination), "size": size, "sha256": value, "cached": False}
            except (requests.RequestException, OSError):
                if attempt + 1 == retries:
                    raise
                time.sleep(min(2**attempt, 30))
    raise RuntimeError("Download did not finish")
