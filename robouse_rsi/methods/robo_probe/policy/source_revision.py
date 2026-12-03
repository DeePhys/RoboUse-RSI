# Adapted from RoboProbe (Apache-2.0); see LICENSE.
from __future__ import annotations

import hashlib
from functools import cache
from pathlib import Path

from robouse_rsi.utils.paths import PROJECT_ROOT

_SOURCE_SUFFIXES = frozenset({".py", ".yml", ".yaml", ".json", ".md", ".sh"})


@cache
def source_revision(*extra_dirs: Path) -> dict[str, str | None]:
    """Record the commit and a content hash that includes uncommitted changes.

    Hash the package, prompts, recipes and any extension directories. Cache
    the result across transcript writes, assuming sources stay fixed in a run.
    """
    checkout = PROJECT_ROOT
    directories = [checkout / "robouse_rsi", *(Path(d).resolve() for d in extra_dirs)]
    return {
        "commit": _git_commit(checkout),
        "adapter_sha1": _source_sha1(checkout, directories),
    }


def _source_sha1(checkout: Path, directories: list[Path]) -> str | None:
    """Hash contents and relative paths so identical checkouts agree across machines."""
    paths = sorted(
        {
            path
            for directory in directories
            for path in directory.rglob("*")
            if path.suffix in _SOURCE_SUFFIXES and path.is_file()
        }
    )
    if not paths:
        return None
    digest = hashlib.sha1()
    for path in paths:
        try:
            body = path.read_bytes()
        except OSError:
            continue
        digest.update(str(path.relative_to(checkout)).encode("utf-8"))
        digest.update(hashlib.sha1(body).digest())
    return digest.hexdigest()


def _git_commit(checkout: Path) -> str | None:
    """The checked-out commit, read out of ``.git`` rather than by running git.

    An adapter runs inside the simulator's environment, which is not promised a
    git binary, and a subprocess per transcript write would not be free either.
    """
    git = checkout / ".git"
    if git.is_file():
        # A linked worktree: .git is a pointer file, and the refs it names live
        # in the repository it was linked from, not beside its own HEAD.
        pointer = git.read_text(encoding="utf-8").partition("gitdir:")[2].strip()
        if not pointer:
            return None
        git = (checkout / pointer).resolve()
    head = _read_text(git / "HEAD")
    if head is None:
        return None
    if not head.startswith("ref:"):
        return head or None
    ref = head.partition("ref:")[2].strip()
    common = _read_text(git / "commondir")
    bases = [git]
    if common:
        bases.append((git / common).resolve())
    for base in bases:
        loose = _read_text(base / ref)
        if loose:
            return loose
    for base in bases:
        packed = _read_text(base / "packed-refs") or ""
        for line in packed.splitlines():
            commit, _, name = line.partition(" ")
            if name.strip() == ref:
                return commit
    return None


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
