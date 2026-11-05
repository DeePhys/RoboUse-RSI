"""Resolve optional task profiles without coupling their code to the core package."""

import hashlib
import re
from pathlib import Path

from openrsi.config.task_packs import pack_root, verify_pack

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
            f"No supported HexaShell profile for {task}; prepare the optional robodojo-shell task pack. "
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
        for filename in ("interface.md",):
            if not (tool / filename).is_file():
                raise FileNotFoundError(tool / filename)
        tools.append(tool)
    for path in (root / "recipes" / f"{task}.md",):
        if not path.is_file():
            raise FileNotFoundError(path)
    return tools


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


def verify_source(root):
    root = Path(root).resolve()
    if not (root / "interface/INTERFACE.md").is_file():
        raise FileNotFoundError(
            f"Shell task resources missing at {root}. Run: python -m openrsi assets task-pack robodojo-shell"
        )
    if (root / "pack.json").exists() or root == pack_root().resolve():
        pack = verify_pack(root)
        return {
            "url": URL,
            "commit": COMMIT,
            "implementation": "openrsi",
            "profiles": str(root),
            "task_pack": pack,
        }
    # Explicit local extensions are allowed; they are not claimed to be a pinned reference.
    return {
        "implementation": "openrsi",
        "profiles": str(root),
        "custom": True,
        "url": None,
        "commit": None,
    }


def activate(root):
    return verify_source(root)
