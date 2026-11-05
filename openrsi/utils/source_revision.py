# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Content provenance for the integrated RoboProbe implementation."""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

_SOURCE_SUFFIXES = frozenset({".py", ".yml", ".yaml", ".json", ".md", ".sh"})


@lru_cache(maxsize=None)
def source_revision(*extra_dirs: Path) -> dict[str, str | None]:
    """Which code produced this episode, for a transcript that outlives it.

    Two answers, because neither is enough alone. The commit is what a reader
    can go and look at; the content hash is what is actually true, since the
    runs worth keeping are made on a checkout with uncommitted work in it.

    The integrated OpenRSI package, including prompt and recipe assets, is
    always hashed. ``extra_dirs`` can include additional extension sources.

    Cached because the tree cannot change under a running episode, while the
    transcript is rewritten on every step.
    """
    here = Path(__file__).resolve()
    checkout = here.parents[2]
    directories = [checkout / "openrsi", *(Path(d).resolve() for d in extra_dirs)]
    return {
        "commit": _git_commit(checkout),
        "adapter_sha1": _source_sha1(checkout, directories),
    }


def _source_sha1(checkout: Path, directories: list[Path]) -> str | None:
    """Hash the adapter sources, keyed by path relative to the checkout.

    Relative, so two machines running the same code agree. The sweep's own arm
    fingerprint does not: it hashes ``sha1sum`` output, which carries absolute
    paths, so it answers "is this the same checkout" rather than "is this the
    same code" and the two numbers are not comparable.
    """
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
