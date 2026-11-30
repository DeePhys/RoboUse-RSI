"""Prepare and verify the frozen runtime separately from the merged implementation."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from robouse_rsi.runtime.launch.processes import run_process
from robouse_rsi.utils.paths import external_assets

DATA = external_assets() / "robouse_rsi/reproduction/data"
RECEIPT = ".robouse-rsi-reproduction.json"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest() -> dict:
    path = DATA / "manifest.json"
    if not path.is_file():
        raise FileNotFoundError(
            f"Missing reference bundle at {path}. Set ROBOUSE_RSI_ASSETS to the external asset directory."
        )
    return json.loads(path.read_text())


def file_manifest(record: dict) -> dict:
    path = DATA / record["files"]
    if digest(path) != record["files_sha256"]:
        raise ValueError("The external reference source manifest has changed")
    return json.loads(path.read_text())


def git(root: Path, *arguments: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *arguments], text=True).strip()


def checkout(root: Path, repository: str, commit: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise FileExistsError(f"Reference checkout must be empty: {root}")
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    git(root, "config", "core.autocrlf", "false")
    git(root, "remote", "add", "origin", repository)
    git(root, "fetch", "--quiet", "--depth=1", "origin", commit)
    git(root, "checkout", "--quiet", "--detach", "FETCH_HEAD")
    if git(root, "rev-parse", "HEAD") != commit:
        raise ValueError(f"Unexpected source revision in {root}")


def verify_files(root: Path, files: dict) -> None:
    changed = [
        name
        for name, expected in files.items()
        if not (root / name).is_file() or digest(root / name) != expected
    ]
    if changed:
        raise ValueError(
            "Reference source differs from the evaluated snapshot: " + ", ".join(changed)
        )


def apply_overlay(root: Path, record: dict) -> None:
    files = file_manifest(record)
    for name, payload in record["overlay"].items():
        source = DATA / payload
        if digest(source) != files[name]:
            raise ValueError(f"Reference overlay has changed: {payload}")
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    verify_files(root, files)


def apply_compatibility(root: Path, record: dict) -> None:
    patch = DATA / record["patch"]
    if digest(patch) != record["patch_sha256"]:
        raise ValueError(f"Compatibility patch has changed: {patch.name}")
    subprocess.run(["git", "-C", str(root), "apply", "--check", str(patch)], check=True)
    subprocess.run(["git", "-C", str(root), "apply", str(patch)], check=True)
    verify_files(root, record["files"])


def write_configurations(staging: Path, destination: Path, spec: dict) -> None:
    directory = staging / "reproduction-configs"
    directory.mkdir()
    configurations = json.loads((DATA / "configurations.json").read_text())
    for name, entry in configurations.items():
        if Path(name).name != name:
            raise ValueError(f"Invalid reference configuration name: {name}")
        source = spec["sources"][entry["source"]]["path"]
        settings = {**entry["settings"], "source_root": str(destination / source)}
        (directory / f"{name}.json").write_text(json.dumps(settings, indent=2) + "\n")


def prepare(root: Path, *, robodojo: bool = False, robocasa: bool = False) -> dict:
    """Own a new checkout; leave existing checkouts and Python environments untouched."""
    root = root.expanduser().absolute()
    if root.exists():
        raise FileExistsError(f"Use a new directory for the reference runtime: {root}")
    root.parent.mkdir(parents=True, exist_ok=True)
    spec = manifest()
    with tempfile.TemporaryDirectory(
        prefix=".robouse-rsi-reference-", dir=root.parent
    ) as temporary:
        staging = Path(temporary) / "runtime"
        runtime = spec["runtime"]
        checkout(staging, runtime["repository"], runtime["commit"])
        apply_overlay(staging, runtime)
        sources = ["pyrualean", "hexashell"] + (["rpent"] if robocasa else [])
        for name in sources:
            source = spec["sources"][name]
            checkout(staging / source["path"], source["repository"], source["commit"])
        if robodojo:
            for name, repository in (
                ("robodojo", "https://github.com/robodojo-benchmark/RoboDojo.git"),
                ("isaaclab", "https://github.com/yuechen0614/IsaacLab.git"),
            ):
                component = spec["compatibility"][name]
                destination = staging / component["path"]
                checkout(destination, repository, component["commit"])
                apply_compatibility(destination, component)
        receipt = {
            "manifest_sha256": digest(DATA / "manifest.json"),
            "sources": sources,
            "robodojo_compatibility": robodojo,
        }
        (staging / RECEIPT).write_text(json.dumps(receipt, indent=2) + "\n")
        write_configurations(staging, root, spec)
        verify(staging)
        if root.exists():
            raise FileExistsError(root)
        staging.rename(root)
    return verify(root)


def verify(root: Path, *, method: str | None = None, robot: str | None = None) -> dict:
    root = root.expanduser().resolve()
    receipt = json.loads((root / RECEIPT).read_text())
    if receipt["manifest_sha256"] != digest(DATA / "manifest.json"):
        raise ValueError("Reference runtime was prepared with a different release manifest")
    spec = manifest()
    if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("Reference runtime must have its own Git checkout")
    if git(root, "rev-parse", "HEAD") != spec["runtime"]["commit"]:
        raise ValueError("Reference runtime base revision has changed")
    files = file_manifest(spec["runtime"])
    verify_files(root, files)
    for name in ("pyrualean", "hexashell"):
        if name not in receipt["sources"]:
            raise ValueError(f"Missing required source in the reference receipt: {name}")
    for name in receipt["sources"]:
        source = spec["sources"][name]
        directory = root / source["path"]
        if git(directory, "rev-parse", "HEAD") != source["commit"]:
            raise ValueError(f"Reference source revision has changed: {name}")
        if git(directory, "status", "--porcelain", "--untracked-files=all"):
            raise ValueError(f"Reference source must be clean: {name}")
    if receipt["robodojo_compatibility"]:
        for component in spec["compatibility"].values():
            directory = root / component["path"]
            if git(directory, "rev-parse", "HEAD") != component["commit"]:
                raise ValueError(f"Compatibility source revision has changed: {directory}")
            verify_files(directory, component["files"])
            changed = set(
                git(
                    directory, "diff", "HEAD", "--name-only", "--ignore-submodules=all"
                ).splitlines()
            )
            if changed - component["files"].keys() or git(
                directory, "ls-files", "--others", "--exclude-standard"
            ):
                raise ValueError(f"Unrecorded compatibility changes in {directory}")
    if method is not None:
        required = "rpent" if robot == "robocasa" else method
        if required not in receipt["sources"]:
            raise ValueError(f"Prepare the reference runtime with --robocasa to install {required}")
        if robot != "robocasa" and not receipt["robodojo_compatibility"]:
            raise ValueError(
                "Prepare the reference runtime with --robodojo for RoboDojo experiments"
            )
    return {
        "root": str(root),
        "runtime_commit": spec["runtime"]["commit"],
        "source_manifest_sha256": spec["runtime"]["files_sha256"],
        "verified_runtime_files": len(files),
        **receipt,
    }


def absolute_arguments(arguments: list[str]) -> list[str]:
    path_options = {
        "--config",
        "--data-root",
        "--sim-python",
        "--output",
        "--rpent-root",
        "--robocasa-assets-path",
        "--vla-model-path",
    }
    result, pending_path = [], False
    for argument in arguments:
        if pending_path:
            result.append(str(Path(argument).expanduser().absolute()))
            pending_path = False
            continue
        name, separator, value = argument.partition("=")
        if name in path_options and separator:
            result.append(name + "=" + str(Path(value).expanduser().absolute()))
        else:
            result.append(argument)
            pending_path = argument in path_options
    return result


def run(root: Path, method: str, arguments: list[str], *, python: str | None = None) -> int:
    """Compatibility entry point for callers supplying the original CLI arguments."""
    from robouse_rsi.cli.reproduction_commands import run_reference

    return run_reference(root, method, arguments, python=python)


def launch(
    root: Path,
    method: str,
    arguments: list[str],
    *,
    robot: str,
    output: Path | None,
    python: str | None = None,
) -> int:
    """Run a verified release in its own interpreter and record the episode receipt."""
    if method == "hexashell" and robot != "robodojo":
        raise ValueError("The evaluated HexaShell reference supports RoboDojo")
    checked = verify(root, method=method, robot=robot)
    root = Path(checked["root"])
    environment = {**os.environ, "PYTHONPATH": str(root), "PYTHONNOUSERSITE": "1"}
    entries = [
        Path(name).parent.name
        for name in file_manifest(manifest()["runtime"])
        if Path(name).parts[1:] == ("__main__.py",) and Path(name).parent.name.isidentifier()
    ]
    if len(entries) != 1:
        raise ValueError("Expected one verified package entry point in the reference release")
    package = entries[0]
    # Pass settings under the verified release's own environment prefix.
    for key, value in os.environ.items():
        if key.startswith("ROBOUSE_RSI_"):
            environment[package.upper() + "_" + key[len("ROBOUSE_RSI_") :]] = value
    environment.pop("PYTHONHOME", None)
    environment.pop("PYTHONSTARTUP", None)
    arguments = absolute_arguments(arguments)
    interpreter = python or sys.executable
    if os.path.sep in interpreter:
        interpreter = str(Path(interpreter).expanduser().absolute())
    command = [interpreter, "-m", package, method, *arguments]
    preview = "--dry-run" in arguments or "--check" in arguments
    if preview or output is None:
        return run_process(command, cwd=root, env=environment)

    import fcntl

    # The frozen launcher creates the episode directory itself.
    output.parent.mkdir(parents=True, exist_ok=True)
    with (output.parent / f".{output.name}.reference.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise FileExistsError(f"Reference output already in use: {output}") from exc
        if output.exists():
            raise FileExistsError(f"Use a new directory for the reference episode: {output}")
        returncode = run_process(command, cwd=root, env=environment)
        if output.is_dir():
            receipt = {
                **checked,
                "method": method,
                "robot": robot,
                "returncode": returncode,
            }
            (output / "reference-runtime.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return returncode
