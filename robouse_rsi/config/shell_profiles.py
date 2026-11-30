"""Resolve optional task profiles without coupling their code to the core package."""

import hashlib
import re
from pathlib import Path

from robouse_rsi.config.task_packs import pack_root, verify_pack

COMMIT = "d1a2a24dc4c528a652b359fd689398530ef941d8"
URL = "https://github.com/HexaFuture/HexaShell"


def base_task(task):
    if not isinstance(task, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", task):
        raise ValueError("Invalid HexaShell task name")
    return task.removesuffix("_random")


def profile(root, task):
    base_task(task)
    if root is None:
        return []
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
    return tools


def task_prompt(root, task, instruction, *, use_reference_notes=False):
    task = base_task(task)
    if not isinstance(instruction, str) or not instruction.strip():
        raise ValueError("The benchmark must supply a nonempty task instruction")
    prompt = instruction
    if use_reference_notes:
        if root is None:
            raise ValueError("Reference notes require an explicit source_root")
        root = Path(root)
        recipe = root / "recipes" / f"{task}.md"
        prompt += "\n\nEXTERNAL TASK RECIPE (user-selected prior):\n" + recipe.read_text()
        notes = root / "tasks" / task / "notes.md"
        if notes.is_file():
            prompt += "\n\nEXTERNAL TASK NOTES (earlier runs):\n" + notes.read_text()
    return prompt + (
        "\n\nRead INTERFACE.md for the robot command contract. "
        "Use robo commands in the shell and view obs/*.png with your image tool. "
        "Use only the supplied interface and observations. "
        "End with robo done when finished; obey the episode and command budgets."
    )


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def verify_source(root):
    if root is None:
        return {"implementation": "robouse_rsi", "profile": "generic", "external_prior": False}
    root = Path(root).resolve()
    if not (root / "interface/INTERFACE.md").is_file():
        raise FileNotFoundError(
            f"Shell task resources missing at {root}. Run: python -m robouse_rsi assets task-pack robodojo-shell"
        )
    if (root / "pack.json").exists() or root == pack_root().resolve():
        pack = verify_pack(root)
        return {
            "url": URL,
            "commit": COMMIT,
            "implementation": "robouse_rsi",
            "profiles": str(root),
            "task_pack": pack,
            "external_prior": True,
        }
    # Explicit local extensions are allowed; they are not claimed to be a pinned reference.
    return {
        "implementation": "robouse_rsi",
        "profiles": str(root),
        "custom": True,
        "external_prior": True,
        "url": None,
        "commit": None,
    }


def activate(root):
    return verify_source(root)
