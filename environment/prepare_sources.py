"""Fetch the selected upstream revisions, preserving existing working trees."""

import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = ROOT / "environment/sources"
TARGETS = {
    "robodojo": ("RoboDojo",),
    "robotwin": ("RoboTwin", "curobo"),
    "robocasa": ("RoboCasa", "robosuite"),
    "libero-pro": ("LIBERO", "LIBERO-PRO", "RLinf"),
    "libero-policy": ("RLinf", "OpenPI-reference", "SAM3"),
    "robodojo-tools": ("RoboDojo-runtime", "RLinf-RoboDojo", "OpenPI-reference", "SAM3"),
    "openwam": ("OpenWAM",),
}


def packages():
    sources = {}
    for name in ("benchmark-dependencies", "benchmark-sources"):
        for entry in json.loads((MANIFESTS / f"{name}.json").read_text())["packages"]:
            sources[entry["name"]] = entry
    for name in ("libero-reference-sources", "model-sources"):
        sources.update(json.loads((MANIFESTS / f"{name}.json").read_text()))
    return sources


def git(path, *args):
    subprocess.run(["git", "-C", path, *args], check=True)


def output(path, *args):
    return subprocess.check_output(["git", "-C", path, *args], text=True).strip("\n")


def prepare(name, source):
    path = ROOT / source["path"]
    commit = source["commit"]
    if (path / ".git").exists():
        head = output(path, "rev-parse", "HEAD")
        if head != commit:
            raise ValueError(
                f"{path}: expected {commit}, found {head}. Preserve or move this checkout before retrying."
            )
    elif (
        name in (*TARGETS["libero-pro"], "RoboDojo-runtime")
        and (path / "OPENRSI_SOURCE.json").is_file()
    ):
        receipt = json.loads((path / "OPENRSI_SOURCE.json").read_text())
        repo = source["url"].removeprefix("https://github.com/").removesuffix(".git")
        matches_repo = receipt.get("repository") == repo or receipt.get("url") == source["url"]
        if not matches_repo or receipt.get("revision") != commit:
            raise ValueError(f"{path}: source receipt does not match the pinned revision")
    elif name == "SAM3" and (path / "SOURCE.json").is_file():
        receipt = json.loads((path / "SOURCE.json").read_text())
        if receipt.get("revision") != commit or not (path / "pyproject.toml").is_file():
            raise ValueError(f"{path}: SAM3 source snapshot does not match the pinned package")
    else:
        if path.is_symlink() or (path.exists() and (not path.is_dir() or any(path.iterdir()))):
            raise ValueError(f"{path}: existing path is not a Git checkout")
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent, prefix=".prepare-") as directory:
            temp = Path(directory) / "source"
            subprocess.run(["git", "init", "--quiet", temp], check=True)
            git(temp, "remote", "add", "origin", source["url"])
            git(temp, "fetch", "--depth=1", "origin", commit)
            git(temp, "checkout", "--quiet", "--detach", commit)
            temp.rename(path)
    if name == "RoboDojo":
        states = output(path, "submodule", "status", "--recursive").splitlines()
        if any(line.startswith(("+", "U")) for line in states):
            raise ValueError(f"{path}: a nested checkout has a conflicting revision")
        if any(line.startswith("-") for line in states):
            git(path, "submodule", "update", "--init", "--recursive")
    print(f"{name} {commit}  {path}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="+", choices=TARGETS)
    args = parser.parse_args()
    sources = packages()
    try:
        for target in args.targets:
            for name in TARGETS[target]:
                prepare(name, sources[name])
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
