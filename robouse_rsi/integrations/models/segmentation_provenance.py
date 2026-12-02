"""Record installed policy dependencies and the actual SAM3 checkpoint."""

import hashlib
import json
import platform
from importlib.metadata import PackageNotFoundError, distribution


def dependency_record(checkpoint=None):
    packages = {}
    for name in (
        "numpy",
        "scipy",
        "Pillow",
        "torch",
        "torchvision",
        "sam3",
        "mcp",
        "uvicorn",
        "httpx",
    ):
        try:
            installed = distribution(name)
        except PackageNotFoundError:
            packages[name] = None
            continue
        packages[name] = {"version": installed.version}
        # Record source commit, never a potentially credential-bearing install URL.
        direct = installed.read_text("direct_url.json")
        if direct:
            packages[name]["vcs_commit"] = (json.loads(direct).get("vcs_info") or {}).get(
                "commit_id"
            )
    record = {"python": platform.python_version(), "packages": packages, "sam3_checkpoint": None}
    if checkpoint is not None:
        digest = hashlib.sha256()
        with checkpoint.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        record["sam3_checkpoint"] = {
            "path": str(checkpoint),
            "bytes": checkpoint.stat().st_size,
            "sha256": digest.hexdigest(),
        }
    return record
