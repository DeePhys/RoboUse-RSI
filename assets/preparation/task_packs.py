"""Prepare selected RoboUse-RSI-owned task extensions from an immutable Git revision."""

import fcntl
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

from robouse_rsi.config.task_packs import content_digest, descriptor, pack_root, verify_pack
from robouse_rsi.utils.paths import PROJECT_ROOT


def _extract(archive, destination, spec):
    """Copy only declared exports; never extract paths, links or executable hooks blindly."""
    exports = spec["exports"]
    seen, total_bytes = set(), 0
    with tarfile.open(archive) as source:
        for member in source:
            if member.isdir():
                continue
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or not member.isfile():
                raise ValueError(f"Invalid task archive entry: {member.name}")
            target = None
            for prefix, mapped in exports.items():
                # Archived revisions may use a different top-level Python package.
                source_path = (
                    PurePosixPath(path.parts[0], prefix[2:])
                    if prefix.startswith("*/")
                    else PurePosixPath(prefix)
                )
                if path == source_path or source_path in path.parents:
                    suffix = path.relative_to(source_path)
                    target = PurePosixPath(mapped) / suffix
                    break
            if target is None:
                raise ValueError(f"Undeclared task archive entry: {member.name}")
            if target.is_absolute() or ".." in target.parts or str(target) in seen:
                raise ValueError(f"Duplicate or escaping task file: {target}")
            seen.add(str(target))
            total_bytes += member.size
            if len(seen) > spec["files"] or total_bytes > spec["bytes"]:
                raise ValueError("Task archive exceeds declared bounds")
            output = destination / target
            output.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(member) as incoming, output.open("wb") as stream:
                shutil.copyfileobj(incoming, stream)
    digest, count = content_digest(destination)
    if digest != spec["content_sha256"] or count != spec["files"]:
        raise ValueError("Downloaded task pack does not match the pinned content")


def _archive(spec, target, source_repo, allow_proxy):
    revision = spec["revision"]
    local = Path(source_repo or PROJECT_ROOT).absolute()
    env = dict(os.environ)
    if not allow_proxy:
        env = {k: v for k, v in env.items() if not k.lower().endswith("_proxy")}
    git = ["git"] + ([] if allow_proxy else ["-c", "http.proxy="])
    # Reading an already available commit also works offline; no checkout is changed.
    found = (
        subprocess.run(
            [*git, "-C", str(local), "cat-file", "-e", revision + "^{commit}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        ).returncode
        == 0
    )
    with tempfile.TemporaryDirectory(prefix="robouse-rsi-task-source-") as temporary:
        if not found:
            local = Path(temporary) / "source.git"
            subprocess.run([*git, "init", "--bare", "--quiet", str(local)], check=True, env=env)
            # The source is this repository, including private-repository access when required.
            # gh handles credentials directly; no token is read or written by RoboUse-RSI.
            auth = ["-c", "credential.helper=!gh auth git-credential"] if shutil.which("gh") else []
            repository = spec["repository"]
            # The numeric GitHub API endpoint survives repository transfers and renames.
            if repository.startswith("https://api.github.com/repositories/"):
                if shutil.which("gh"):
                    repository = subprocess.check_output(
                        ["gh", "api", repository, "--jq", ".clone_url"], text=True, env=env
                    ).strip()
                else:
                    from urllib.request import ProxyHandler, build_opener

                    opener = build_opener() if allow_proxy else build_opener(ProxyHandler({}))
                    with opener.open(repository, timeout=30) as response:
                        repository = json.load(response)["clone_url"]
            subprocess.run(
                [
                    *git,
                    *auth,
                    "-C",
                    str(local),
                    "fetch",
                    "--quiet",
                    "--depth=1",
                    "--no-tags",
                    repository,
                    revision,
                ],
                check=True,
                env=env,
            )
        subprocess.run(
            [
                *git,
                "-C",
                str(local),
                "archive",
                "--format=tar",
                "--output",
                str(target),
                revision,
                *(name + "/*" if name.startswith("*/") else name for name in spec["exports"]),
            ],
            check=True,
            env=env,
        )


def prepare(
    name="robodojo-shell", *, destination=None, source_repo=None, archive=None, allow_proxy=False
):
    spec = descriptor(name)
    destination = Path(destination or pack_root(name)).expanduser().absolute()
    destination.parent.mkdir(parents=True, exist_ok=True)
    lock = destination.parent / ("." + destination.name + ".lock")
    with lock.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        if destination.exists():
            verify_pack(destination, spec)
            return {"path": str(destination), "cached": True, "revision": spec["revision"]}
        with tempfile.TemporaryDirectory(prefix=".prepare-", dir=destination.parent) as temporary:
            stage = Path(temporary) / "pack"
            stage.mkdir()
            if archive is None:
                archive = Path(temporary) / "source.tar"
                _archive(spec, archive, source_repo, allow_proxy)
            _extract(archive, stage, spec)
            (stage / "pack.json").write_text(
                json.dumps(
                    {
                        "name": name,
                        "schema": "shell-tools-v1",
                        "revision": spec["revision"],
                        "repository": spec["repository"],
                        "content_sha256": spec["content_sha256"],
                        "files": spec["files"],
                        "implementation": "robouse_rsi",
                    },
                    indent=2,
                )
                + "\n"
            )
            stage.rename(destination)
    return {"path": str(destination), "cached": False, "revision": spec["revision"]}
