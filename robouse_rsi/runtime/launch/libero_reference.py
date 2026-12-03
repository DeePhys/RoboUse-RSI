"""Delegate LIBERO-10-Swap to the original upstream agent and robot implementations."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from robouse_rsi.runtime.launch.processes import run_process
from robouse_rsi.utils.hashing import file_sha256 as digest
from robouse_rsi.utils.paths import PACKAGE_ROOT

SPEC = PACKAGE_ROOT / "config/integrations/libero_baselines.json"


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


def specification() -> dict:
    return json.loads(SPEC.read_text())


def verify(root: Path) -> dict:
    spec = specification()
    for name, source in spec["sources"].items():
        path = root / source["path"]
        if not (path / ".git").exists():
            raise FileNotFoundError(f"Missing {name} source at {path}; run libero-baseline prepare")
        if git(path, "rev-parse", "HEAD") != source["commit"]:
            raise ValueError(f"{path}: expected source commit {source['commit']}")
        changed = git(path, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules")
        if changed:
            raise ValueError(f"{path}: official source is modified: {changed}")
    return spec


def prepare(root: Path) -> dict:
    """Create a new source tree atomically; never change an existing checkout."""
    root = root.absolute()
    if root.exists():
        raise FileExistsError(f"Source destination already exists: {root}")
    root.parent.mkdir(parents=True, exist_ok=True)
    spec = specification()
    with tempfile.TemporaryDirectory(prefix="libero-sources-", dir=root.parent) as temporary:
        staging = Path(temporary) / "sources"
        staging.mkdir()
        for source in spec["sources"].values():
            checkout(staging / source["path"], source["url"], source["commit"])
        verify(staging)
        staging.rename(root)
    return spec


def environment_file(path: Path | None) -> dict:
    """Read plain assignments without executing shell code or changing the caller's environment."""
    values = {}
    if path is None:
        return values
    for line in path.read_text().splitlines():
        line = line.strip().removeprefix("export ")
        if not line or line.startswith("#"):
            continue
        name, separator, value = line.partition("=")
        if not separator or not name.isidentifier():
            raise ValueError("Unsupported environment assignment; use export NAME=literal")
        parts = shlex.split(value, comments=True)
        if len(parts) > 1 or "$" in value or "`" in value:
            raise ValueError(f"Use a literal value in --sim-env for {name}")
        values[name] = parts[0] if parts else ""
    return values


def launch_command(args, spec: dict) -> tuple[list[str], dict]:
    source = args.root / spec["sources"][args.method]["path"]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HEXASHELL_", "PYRUALEAN_"))}
    env.update(environment_file(args.sim_env))
    env.pop("PYTHONHOME", None)
    # The policy and its spawned servers import the pinned source, even with another editable install.
    paths = [source / "src" if args.method == "pyrualean" else source, PACKAGE_ROOT.parent]
    if args.method == "pyrualean":
        paths.insert(1, args.root / "RPent")
        env["RPENT_ROOT"] = str(args.root / "RPent")
        env["RPENT_REPO_ROOT"] = str(args.root / "RPent")
    env.update(
        PYTHONPATH=os.pathsep.join(map(str, paths)),
        MUJOCO_GL="egl",
        PYOPENGL_PLATFORM="egl",
        LIBERO_TYPE="pro",
        ROBOT_PLATFORM="LIBERO",
        XLA_PYTHON_CLIENT_PREALLOCATE="false",
    )
    command = [str(args.python)]
    if args.action == "smoke":
        command += [
            "-m",
            "robouse_rsi",
            "libero-baseline-smoke-worker",
            "--method",
            args.method,
            "--task",
            str(args.task),
            "--seed",
            str(args.seed),
            "--gpu",
            str(args.gpu),
            "--output",
            str(args.output),
        ]
        if args.sim_python:
            command += ["--sim-python", str(args.sim_python)]
        if args.sim_env:
            command += ["--sim-env", str(args.sim_env)]
        return command, env
    if args.method == "pyrualean":
        command += [
            "-m",
            "pyrualean.play",
            "--robot",
            "libero",
            "--libero-type",
            "pro",
            "--suite",
            spec["suite"],
            "--task",
            str(args.task),
            "--seed",
            str(args.seed),
            "--arm",
            "cells",
            "--out",
            str(args.output / "episode"),
            "--runtime",
            args.runtime,
            "--model",
            args.model,
            "--reasoning",
            args.reasoning,
            "--max-turns",
            str(args.max_turns),
            "--budget-s",
            str(args.budget_s),
            "--max-episode-steps",
            str(args.max_steps or 10000),
            "--cuda-device",
            str(args.gpu),
            "--rpent-root",
            str(args.root / "RPent"),
            "--images",
            "on-demand",
            "--feedback",
            "pure",
            "--api-key-env",
            args.api_key_env,
        ]
        for flag, value in (
            ("--base-url", args.api_base),
            ("--vla-endpoint", args.vla_endpoint),
            ("--sam3-endpoint", args.sam3_endpoint),
        ):
            if value:
                command += [flag, value]
        if args.runtime == "openai":
            command += [
                "--openai-max-tokens",
                "8192",
                "--openai-extra-body",
                json.dumps({"reasoning_effort": args.reasoning}),
            ]
    else:
        # HexaShell reads OPENAI_API_KEY itself. Neither the command nor the receipt contains the key.
        env["OPENAI_API_KEY"] = os.environ.get(args.api_key_env, "")
        command += [
            "-m",
            "hexashell.benches.run",
            "--bench",
            "libero",
            "--task",
            f"{spec['suite']}_t{args.task}",
            "--seed",
            str(args.seed),
            "--python",
            str(args.sim_python),
            "--egl",
            str(args.gpu),
            "--out",
            str(args.output / "episode"),
        ]
        if args.sim_env:
            command += ["--env-file", str(args.sim_env)]
        settings = {
            "api": "openai",
            "api_base": args.api_base or "https://api.openai.com/v1",
            "api_key_file": "",
            "model": args.model,
            "reasoning_effort": args.reasoning,
            "skills": args.skills,
            "max_turns": args.max_turns,
            "budget_s": args.budget_s,
            "images_max": 20,
            "images_low": 14,
            "sam3_url": args.sam3_url,
        }
        for name, value in settings.items():
            command += ["--set", f"{name}={value}"]
    return command, env


def native_result(
    output: Path, method: str, *, task: int | None = None, seed: int | None = None
) -> dict:
    """Require a native boolean verdict; process exit and the model's finish are not scores."""
    episode = output / "episode"
    if method == "pyrualean":
        files = [episode / "result.json"] if (episode / "result.json").is_file() else []
    else:
        files = list(episode.glob("*/result.json"))
    if len(files) != 1:
        raise ValueError(f"Expected one native result.json, found {len(files)} in {output}")
    row = json.loads(files[0].read_text())
    if method == "pyrualean":
        success = row.get("environment_success")
        if row.get("status") not in {"completed", "call_budget", "timeout", "malformed"} or row.get(
            "error"
        ):
            raise ValueError(f"PyRUA-Lean did not complete: {row.get('status')}")
    else:
        verdict = row.get("verdict") or {}
        success = verdict.get("success")
        if verdict.get("failure") or row.get("end") not in {
            "finish",
            "episode_over",
            "turn_limit",
            "time_limit",
            "no_tool_call",
        }:
            raise ValueError(f"HexaShell did not complete: {row.get('end')}: {verdict}")
        if row.get("success") is not success:
            raise ValueError(f"HexaShell result disagrees with its native verdict: {files[0]}")
    if type(success) is not bool:
        raise ValueError(f"No native success verdict in {files[0]}")
    if task is not None:
        expected_task = task if method == "pyrualean" else f"libero_10_swap_t{task}"
        if (
            row.get("suite") != "libero_10_swap"
            or row.get("task") != expected_task
            or row.get("seed") != seed
        ):
            raise ValueError(f"Native result belongs to a different task/seed: {files[0]}")
    return {
        "success": success,
        "record": str(files[0].relative_to(output)),
        "end": row.get("end", row.get("status")),
    }


def execute(args) -> int:
    args.root = args.root.absolute()
    args.output = args.output.absolute()
    args.python = args.python.absolute()
    for name in ("sim_python", "sim_env"):
        if getattr(args, name):
            setattr(args, name, getattr(args, name).absolute())
    if args.seed < 0 or args.gpu < 0 or args.max_turns <= 0 or args.budget_s <= 0:
        raise ValueError("seed/gpu must be nonnegative and max-turns/budget-s positive")
    if args.max_steps is not None and (args.max_steps <= 0 or args.method != "pyrualean"):
        raise ValueError("--max-steps must be positive and is supported only by PyRUA-Lean")
    if args.skills and args.method != "hexashell":
        raise ValueError("--skills is supported only by HexaShell")
    if args.method == "hexashell" and (args.sim_python is None or args.runtime != "openai"):
        raise ValueError("HexaShell requires --sim-python and --runtime openai")
    spec = verify(args.root)
    command, env = launch_command(args, spec)
    protocol = dict(spec["protocols"][args.method])
    protocol.update(
        max_turns=args.max_turns,
        budget_s=args.budget_s,
        model=args.model,
        reasoning=args.reasoning,
        runtime=args.runtime,
    )
    if args.method == "pyrualean":
        protocol.update(max_steps=args.max_steps or 10000, images="on-demand", feedback="pure")
    else:
        protocol.update(skills=args.skills, images_max=20, images_low=14)
    receipt = {
        "method": args.method,
        "suite": spec["suite"],
        "task": args.task,
        "seed": args.seed,
        "action": args.action,
        "sources": spec["sources"],
        "spec_sha256": digest(SPEC),
        "command": command,
        "protocol": protocol,
    }
    if args.method == "hexashell":
        receipt["edition"] = "standard"
    print(json.dumps(receipt, ensure_ascii=False, indent=2), flush=True)
    if args.dry_run:
        return 0
    if args.output.exists():
        raise FileExistsError(f"Use a fresh --output directory: {args.output}")
    args.output.mkdir(parents=True)
    record = args.output / "baseline.json"
    record.write_text(json.dumps(receipt, indent=2) + "\n")
    try:
        with (args.output / "launch.log").open("wb") as log:
            code = run_process(command, cwd=args.root, env=env, stdout=log, stderr=log)
        receipt["returncode"] = code
        if code:
            print(
                f"Official runtime exited {code}; see {args.output / 'launch.log'}", file=sys.stderr
            )
            return code if code > 0 else 128 - code
        if args.action == "run":
            receipt["native_result"] = native_result(
                args.output, args.method, task=args.task, seed=args.seed
            )
        else:
            report = json.loads((args.output / "smoke.json").read_text())
            if report.get("passed") is not True or report.get("method") != args.method:
                raise ValueError("Official simulator smoke did not produce a passing report")
        return 0
    except BaseException as exc:
        receipt["error"] = {"type": type(exc).__name__, "message": str(exc)}
        raise
    finally:
        record.write_text(json.dumps(receipt, indent=2) + "\n")
