"""Pinned, optional task extensions; absent packs never trigger implicit downloads."""

import hashlib
import json
import os
from pathlib import Path

from robouse_rsi.utils.paths import PROJECT_ROOT, bundled_root, external_assets


def descriptor(name="robodojo-shell"):
    if name != "robodojo-shell":
        raise ValueError(f"Unknown task pack: {name}")
    manifest = bundled_root() / "assets/manifests/task-packs.json"
    return json.loads(manifest.read_text())[name]


def pack_root(name="robodojo-shell"):
    spec = descriptor(name)
    default = (
        external_assets() / "data/task-packs"
        if os.environ.get("ROBOUSE_RSI_ASSETS") or (PROJECT_ROOT / ".git").exists()
        else Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        / "robouse_rsi/task-packs"
    )
    root = Path(os.environ.get("ROBOUSE_RSI_TASK_PACK_ROOT", default))
    return root.expanduser().absolute() / name / spec["revision"][:12]


def content_digest(root):
    """Digest relative names and bytes; interpreter caches are not source files."""
    root = Path(root)
    digest, count = hashlib.sha256(), 0
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_symlink():
            raise ValueError(f"Task pack cannot contain symlinks: {relative}")
        if "__pycache__" in relative.parts or relative.as_posix() == "pack.json":
            continue
        if path.is_file():
            value = hashlib.sha256(path.read_bytes()).hexdigest()
            digest.update((relative.as_posix() + "\0" + value + "\n").encode())
            count += 1
    return digest.hexdigest(), count


def verify_pack(root, spec=None):
    root = Path(root)
    if root.is_symlink():
        raise ValueError("Task pack root cannot be a symlink")
    metadata = root / "pack.json"
    if not metadata.is_file():
        raise FileNotFoundError(
            f"Task pack is not prepared: {root}. Run: python -m robouse_rsi assets task-pack robodojo-shell"
        )
    saved = json.loads(metadata.read_text())
    spec = descriptor(saved["name"]) if spec is None else spec
    if saved.get("schema") != "shell-tools-v1" or saved.get("revision") != spec["revision"]:
        raise ValueError("Task pack contract or revision mismatch")
    if saved.get("content_sha256") != spec["content_sha256"] or saved.get("files") != spec["files"]:
        raise ValueError("Task pack metadata mismatch")
    digest, count = content_digest(root)
    if digest != spec["content_sha256"] or count != spec["files"]:
        raise ValueError("Task pack content mismatch; prepare a clean copy before running")
    return saved
