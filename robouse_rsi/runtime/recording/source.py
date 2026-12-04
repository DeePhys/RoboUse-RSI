"""Record the Git revision and fingerprints of local experiment code."""

import hashlib
import os
import subprocess
from pathlib import Path

from robouse_rsi.utils.hashing import file_sha256
from robouse_rsi.utils.redaction import contains_credentials

_SOURCE_PATHS = ("robouse_rsi", "environment", "pyproject.toml")
_TEXT_SUFFIXES = {".py", ".yaml", ".yml", ".json", ".sh", ".toml", ".md"}


def code_manifest(project, run_directory, *, capture_source, write_artifact):
    """Describe working-tree changes relative to HEAD, optionally saving source text."""

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=project, stderr=subprocess.DEVNULL)

    try:
        checkout = Path(os.fsdecode(git("rev-parse", "--show-toplevel")).rstrip("\n"))
        if checkout.resolve() != project.resolve():
            return {"commit": None}
        commit = git("rev-parse", "HEAD").decode("ascii").strip()
        changes = git(
            "status", "--porcelain=v1", "-z", "--no-renames", "-uall", "--", *_SOURCE_PATHS
        )
    except (OSError, subprocess.SubprocessError):
        return {"commit": None}

    files = {}
    for change in changes.split(b"\0"):
        if not change:
            continue
        name = os.fsdecode(change[3:])
        path = project / name
        if path.is_relative_to(run_directory):
            continue
        entry = {"status": change[:2].decode("ascii").strip()}
        files[name] = entry
        try:
            # Git can track symlinks. Keep their status without reading their targets.
            if (
                path.is_symlink()
                or not path.resolve().is_relative_to(project)
                or not path.is_file()
            ):
                continue
            if not capture_source or path.suffix not in _TEXT_SUFFIXES:
                entry["sha256"] = file_sha256(path)
                continue
            content = path.read_bytes()
            entry["sha256"] = hashlib.sha256(content).hexdigest()
            text = content.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if contains_credentials(text):
            entry["source_omitted"] = "credential pattern"
        else:
            entry["source_ref"] = write_artifact(content, ".txt", group="code")

    return {"commit": commit, "dirty": bool(files), "files": files}
