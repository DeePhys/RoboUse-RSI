"""Resolve a released task profile and verify its unmodified source revision."""

import hashlib
import importlib
import re
import subprocess
import sys
from pathlib import Path

COMMIT = "d1a2a24dc4c528a652b359fd689398530ef941d8"
URL = "https://github.com/HexaFuture/HexaShell"


def base_task(task):
    if not isinstance(task, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", task):
        raise ValueError("Invalid HexaShell task name")
    return task.removesuffix("_random")


def profile(root, task):
    root = Path(root).resolve()
    task = base_task(task)
    directory = root / "tasks" / task
    enabled = directory / "enabled_tools.txt"
    if not enabled.is_file():
        raise ValueError(
            f"No supported HexaShell profile for {task}; initialize third_party/HexaShell. "
            "The eight Open tasks require an additional executor and are not supported."
        )
    tools = []
    for line in enabled.read_text().splitlines():
        name = line.split("#", 1)[0].strip()
        if not name:
            continue
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", name):
            raise ValueError(f"Invalid tool directory: {name}")
        local = directory / "tools" / name
        tool = local if local.is_dir() else root / "tools" / name
        for filename in ("tool.py", "interface.md"):
            if not (tool / filename).is_file():
                raise FileNotFoundError(tool / filename)
        tools.append(tool)
    for path in (root / "recipes" / f"{task}.md",):
        if not path.is_file():
            raise FileNotFoundError(path)
    return tools


def verify_source(root):
    root = Path(root).resolve()
    if not (root / "hexashell/server/core.py").is_file():
        raise FileNotFoundError("Run git submodule update --init third_party/HexaShell")

    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

    if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("HexaShell source_root must be its own pinned Git checkout")
    if git("rev-parse", "HEAD") != COMMIT or git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError(f"HexaShell must be clean and pinned to {COMMIT}")
    return {"url": URL, "commit": COMMIT, "source_root": str(root)}


def activate(root):
    """Expose only the selected upstream helper package, never old RoboICL code."""
    root = Path(root).resolve()
    verify_source(root)
    loaded = sys.modules.get("hexashell")
    if loaded is not None and Path(loaded.__file__).resolve().parent != root / "hexashell":
        raise ValueError("Another HexaShell helper package is already imported")
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    importlib.invalidate_caches()


def task_prompt(root, task, instruction):
    root, task = Path(root), base_task(task)
    if not isinstance(instruction, str) or not instruction.strip():
        raise ValueError("The benchmark must supply a nonempty task instruction")
    notes = root / "tasks" / task / "notes.md"
    return (
        instruction
        + "\n\nTASK RECIPE:\n"
        + (root / "recipes" / f"{task}.md").read_text()
        + (
            "\n\nTASK NOTES (from earlier runs of the same tools in other scenes):\n"
            + notes.read_text()
            if notes.is_file()
            else ""
        )
        + "\n\nRead INTERFACE.md for the robot manual and extra tools. "
        "Use robo commands in the shell and view obs/*.png with your image tool. "
        "Use only the supplied interface and observations. Keep operating until "
        "the episode is over, following the manual's stopping rules."
    )


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()
