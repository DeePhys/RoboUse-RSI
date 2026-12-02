"""Run explicit RoboProbe cases through the existing RoboUse-RSI benchmark host."""

import json
import os
import shutil
from pathlib import Path

from robouse_rsi.runtime.hosts.motion.host import (
    apply_reference_defaults,
    resolve_environment_paths,
)
from robouse_rsi.runtime.launch.commands import launch_environment
from robouse_rsi.runtime.launch.processes import run_process
from robouse_rsi.utils.paths import PROJECT_ROOT


def build_commands(tasks, *, python, data_root, output, mode="eef", seed=0, max_steps=None):
    if mode not in {"eef", "joint"}:
        raise ValueError("mode must be eef or joint")
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a non-negative integer")
    if max_steps is not None and (type(max_steps) is not int or max_steps <= 0):
        raise ValueError("max_steps must be positive")
    executable = os.fspath(python)
    if not executable.strip() or "\x00" in executable:
        raise ValueError("python must be a non-empty executable path or name")
    if "/" in executable:
        executable = str(Path(executable).expanduser().absolute())
    else:
        executable = shutil.which(executable) or executable
    data_root, output = Path(data_root).expanduser().resolve(), Path(output).expanduser().resolve()
    commands = []
    for task in tasks:
        for layout in task.layouts:
            directory = output / task.name / f"seed-{seed}-layout-{layout}"
            command = [
                executable,
                "-m",
                "robouse_rsi.cli.main",
                "serve",
                "robodojo",
                "--task",
                task.name,
                "--seed",
                str(seed),
                "--layout",
                str(layout),
                "--data-root",
                str(data_root),
                "--results-root",
                str(directory),
                "--port",
                "0",
                "--policy-name",
                f"motion_{mode}",
                "--rollout",
                f"motion_{mode}",
                "--headless",
                "--enable_cameras",
                "--kit_args=--enable isaacsim.replicator.behavior --enable isaacsim.sensors.camera "
                "--/app/updateOrder/checkForHydraRenderComplete=1000 "
                "--/app/renderer/waitIdle=true --/app/hydraEngine/waitIdle=true",
            ]
            if max_steps is not None:
                command.extend(["--max-steps", str(max_steps)])
            commands.append(command)
    return commands


def run_batch(
    tasks,
    *,
    dry_run=False,
    policy_factory=None,
    memory_selector=None,
    prompt_files=None,
    **settings,
):
    if prompt_files is not None:
        from robouse_rsi.config.prompt_sources import validate_prompt_files

        validate_prompt_files(prompt_files)
    if policy_factory is not None:
        from robouse_rsi.utils.plugins import load_factory

        load_factory(policy_factory)
    if memory_selector is not None:
        from robouse_rsi.config.memory_selection import validate_selector

        validate_selector({"selector": memory_selector}, protocol="indices")
    commands = build_commands(tasks, **settings)
    if dry_run:
        return {
            "commands": commands,
            "policy_factory": policy_factory,
            "memory_selector": memory_selector,
            "prompt_files": prompt_files,
            "official_robodojo_2100": False,
            "scope": "Explicit layouts only; simulator, assets and provider are not checked.",
        }
    output = Path(settings["output"]).expanduser().resolve()
    if (output / "batch.json").exists():
        raise FileExistsError(f"Refusing to overwrite previous batch: {output / 'batch.json'}")
    for command in commands:
        directory = Path(command[command.index("--results-root") + 1])
        if directory.exists() and (not directory.is_dir() or any(directory.iterdir())):
            raise FileExistsError(f"Refusing to overwrite previous case: {directory}")
    output.mkdir(parents=True, exist_ok=True)
    records = []
    for command in commands:
        directory = Path(command[command.index("--results-root") + 1])
        environment = resolve_environment_paths(apply_reference_defaults(launch_environment()))
        # Each case receives a new identity from the existing benchmark host.
        environment.pop("ROBODOJO_RUN_ID", None)
        environment.pop("ROBOUSE_RSI_MOTION_OUTPUT", None)
        environment.pop("ROBOUSE_RSI_MOTION_POLICY_FACTORY", None)
        environment.pop("ROBOUSE_RSI_MOTION_MEMORY_SELECTOR", None)
        environment.pop("ROBOUSE_RSI_POLICY_PROMPT_FILES", None)
        if prompt_files is not None:
            environment["ROBOUSE_RSI_POLICY_PROMPT_FILES"] = json.dumps(prompt_files)
        if policy_factory is not None:
            environment["ROBOUSE_RSI_MOTION_POLICY_FACTORY"] = policy_factory
        if memory_selector is not None:
            environment["ROBOUSE_RSI_MOTION_MEMORY_SELECTOR"] = json.dumps(memory_selector)
        environment["PATH"] = (
            str(Path(command[0]).absolute().parent) + os.pathsep + environment.get("PATH", "")
        )
        code = run_process(command, cwd=PROJECT_ROOT, env=environment)
        records.append({"command": command, "returncode": code})
        (output / "batch.json").write_text(json.dumps({"cases": records}, indent=2) + "\n")
        if code:
            return code
    return 0
