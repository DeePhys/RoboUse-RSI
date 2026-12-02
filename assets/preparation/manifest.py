"""Download a pinned model manifest without environment proxy settings by default."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from robouse_rsi.integrations.transport.download import download_file


def download_manifest(entries, destination, *, workers=3, allow_proxy=False):
    destination = Path(destination).expanduser().resolve()
    if type(workers) is not int or not 1 <= workers <= 16:
        raise ValueError("workers must be in 1..16")
    targets = set()
    for entry in entries:
        if set(entry) - {"url", "path", "size", "sha256"}:
            raise ValueError("Unknown download manifest fields")
        path = (destination / entry["path"]).resolve()
        if not path.is_relative_to(destination) or path == destination or path in targets:
            raise ValueError("Duplicate or escaping artifact path")
        targets.add(path)
        if type(entry["size"]) is not int or entry["size"] < 0:
            raise ValueError("Artifact requires a nonnegative byte count")

    def fetch(entry):
        return download_file(
            entry["url"],
            destination / entry["path"],
            size=entry["size"],
            sha256=entry.get("sha256"),
            allow_proxy=allow_proxy,
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fetch, entries))
