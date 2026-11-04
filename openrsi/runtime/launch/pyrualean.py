"""Launch a PyRUA-Lean attempt using the existing RoboDojo evaluation host."""

import json
import os
import re
import subprocess
import time

from openrsi.config.pyrualean import PyRUALeanConfig
from openrsi.integrations.pyrualean.source import verify_source
from openrsi.methods.registry import builtin_methods
from openrsi.runtime.artifacts import ArtifactStore
from openrsi.runtime.launch.processes import owned_process
from openrsi.utils.paths import PROJECT_ROOT


def check_policy(config_path, config):
    if not config.policy_python.is_file():
        raise FileNotFoundError(f"Install the policy environment: {config.policy_python}")
    command = [
        str(config.policy_python),
        "-m",
        "openrsi.cli.main",
        "pyrualean-worker",
        "--config",
        str(config_path),
        "--check",
    ]
    environment = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT), "PYTHONNOUSERSITE": "1"}
    environment.pop("PYTHONHOME", None)
    completed = subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return json.loads(completed.stdout)


def run_from_options(args):
    config_path = args.config.expanduser().absolute()
    config = PyRUALeanConfig.load(config_path)
    builtin_methods().build(config.method, context_kind="native_policy")
    for name in ("seed", "layout", "gpu"):
        value = getattr(args, name)
        if type(value) is not int or value < 0:
            raise ValueError(f"{name} must be nonnegative")
    if args.max_steps is not None and (type(args.max_steps) is not int or args.max_steps < 1):
        raise ValueError("max_steps must be positive")
    if args.seed not in (0, 1, 2):
        raise ValueError("PyRUA-Lean's RoboDojo host supports layout sets 0, 1 and 2")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", args.task) or args.task.endswith("_random"):
        raise ValueError("Use a base task name and --variant random if needed")
    if args.variant not in ("standard", "random"):
        raise ValueError("Invalid variant")
    task = args.task + ("_random" if args.variant == "random" else "")
    source = verify_source(config.source_root)
    output = args.output.expanduser().absolute()
    command = [
        str(args.sim_python.expanduser().absolute()),
        "-u",
        "-m",
        "openrsi.cli.main",
        "serve",
        "robodojo",
        "--rollout",
        "pyrualean",
        "--agent-config",
        str(config_path),
        "--task",
        task,
        "--seed",
        str(args.seed),
        "--layout",
        str(args.layout),
        "--data-root",
        str(args.data_root.expanduser().resolve()),
        "--results-root",
        str(output),
        "--port",
        "1",
        "--policy-name",
        "PyRUA_Lean",
        "--headless",
        "--enable_cameras",
        "--kit_args=--/app/updateOrder/checkForHydraRenderComplete=1000 --/app/renderer/waitIdle=true --/app/hydraEngine/waitIdle=true",
    ]
    if args.capture_only:
        command.append("--capture-only")
    if args.max_steps is not None:
        command += ["--max-steps", str(args.max_steps)]
    description = {
        "method": config.method,
        "source": source,
        "task": task,
        "seed": args.seed,
        "layout": args.layout,
        "gpu": args.gpu,
        "command": command,
        "execution": "not_started",
    }
    if args.dry_run:
        return description
    dependencies = check_policy(config_path, config)
    if args.check:
        return {**description, "policy": dependencies, "completed": True, "scored": False}
    if not args.sim_python.expanduser().is_file():
        raise FileNotFoundError(args.sim_python)
    layout = (
        args.data_root.expanduser()
        / f"Assets/Eval_Layout/RoboDojo/arx_x5/{args.seed}/{task}_{args.layout}.json"
    )
    if not layout.is_file():
        raise FileNotFoundError(layout)
    if not args.capture_only:
        config.checkpoint()
        config.endpoint()
        if not dependencies["sam3_installed"]:
            raise RuntimeError("Install upstream SAM3 and CUDA torch in policy_python")
        if not os.environ.get(config.api_key_env):
            raise ValueError(f"Set {config.api_key_env} for the OpenAI-compatible model endpoint")
    output.mkdir(parents=True, exist_ok=False)
    store = ArtifactStore(output)
    store.write("invocation.json", {**description, "policy": dependencies})
    environment = {
        **os.environ,
        "PYTHONPATH": str(PROJECT_ROOT),
        "PYTHONNOUSERSITE": "1",
        "CUDA_VISIBLE_DEVICES": str(args.gpu),
        "ASTRA_LOG_DIR": str(output),
    }
    environment.pop("PYTHONHOME", None)
    result = {"method": "pyrualean", "completed": False, "scored": False, "success": None}
    started = time.monotonic()
    try:
        with (output / "simulator.log").open("w") as log:
            with owned_process(
                command, cwd=PROJECT_ROOT, env=environment, stdout=log, stderr=log
            ) as process:
                code = process.wait(timeout=config.max_wall_seconds + 300)
        path = output / "pyrualean/result.json"
        if path.is_file():
            result = json.loads(path.read_text())
        else:
            result["error"] = "Simulator produced no PyRUA-Lean result; see simulator.log"
        result["returncode"] = code
        if code:
            result.update(completed=False, scored=False, success=None)
    except BaseException as exc:
        result["error"] = {"type": type(exc).__name__, "detail": str(exc)}
        raise
    finally:
        result["total_wall_seconds"] = time.monotonic() - started
        store.write("result.json", result)
    return result
