"""Restore known RoboUse-RSI patches to pinned upstream sources; never apply patches."""

import argparse
import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RETIRED = [
    ("third_party/RoboDojo/third_party/IsaacLab", "migrations/isaaclab-disable-hang-dialog.patch"),
    ("third_party/RoboDojo/third_party/IsaacLab", "migrations/isaaclab-sim6.patch"),
    ("third_party/RoboDojo", "migrations/robodojo-sim6.patch"),
]


# SHA-256 of the pinned and formerly patched versions of the two service files.
SERVICE_FILES = {
    "src/eval_client/eval_env.py": (
        "3ae75304d8a840ede2589441f987824f50b2a89cc2ef37f4d43ce0a8dbc4fd88",
        "a3fcb6c1e32d00fe96bd23373ba7bad927c9860be96387db5905e0fcde8cafef",
    ),
    "env/global_configs.py": (
        "e96f6141b42e635d69bba5b4727fb1fec54f8965431b3a70d95fe5dcd3d0ee45",
        "e99a4784100339892fd105d7d9f1b49ee1d5c13b48fd87f71dc2b1b2a0158516",
    ),
}


def service_restorations(directory):
    actions = []
    for filename, (upstream, installed) in SERVICE_FILES.items():
        path = directory / filename
        current = hashlib.sha256(path.read_bytes()).hexdigest()
        if current == upstream:
            continue
        if current != installed:
            raise RuntimeError(f"Conflicting third-party edits: {path}")
        git = ["git", "-C", str(directory)]
        original = subprocess.check_output([*git, "show", f"HEAD:{filename}"])
        if hashlib.sha256(original).hexdigest() != upstream:
            raise RuntimeError(f"Unexpected upstream revision for {path}")
        actions.append((filename, [*git, "restore", "--source=HEAD", "--worktree", "--", filename]))
    return actions


def plan(root=ROOT):
    """Check every patch before any mutation; never reset user-modified sources."""
    actions = service_restorations(root / "third_party/RoboDojo")
    for relative, name in RETIRED:
        command = ["git", "-C", str(root / relative), "apply"]
        patch = str(root / "environment" / name)
        applied = (
            subprocess.run(
                command + ["--reverse", "--check", patch], capture_output=True
            ).returncode
            == 0
        )
        clean = subprocess.run(command + ["--check", patch], capture_output=True).returncode == 0
        if not applied and not clean:
            raise RuntimeError(
                f"Conflicting third-party edits: {relative} ({name}); preserve and review them before retrying"
            )
        if applied:
            actions.append((name, command + ["--reverse", patch]))
    return actions


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Report required changes without editing"
    )
    args = parser.parse_args(argv)
    actions = plan()
    if args.check:
        for name, _ in actions:
            print("pending:", name)
        return int(bool(actions))
    for name, command in actions:
        subprocess.run(command, check=True)
        print("removed:", name)
    print("Pinned upstream sources restored; environment adaptation is owned by RoboUse-RSI")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
