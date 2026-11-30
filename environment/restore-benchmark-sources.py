"""Restore known RoboUse-RSI patches to pinned upstream sources; never apply patches."""

import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RETIRED = [
    ("third_party/RoboDojo", "migrations/robodojo-openrsi-services.patch"),
    ("third_party/RoboDojo/third_party/IsaacLab", "migrations/isaaclab-disable-hang-dialog.patch"),
    ("third_party/RoboDojo/third_party/IsaacLab", "migrations/isaaclab-sim6.patch"),
    ("third_party/RoboDojo", "migrations/robodojo-sim6.patch"),
]


def plan(root=ROOT):
    """Check every patch before any mutation; never reset user-modified sources."""
    actions = []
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
