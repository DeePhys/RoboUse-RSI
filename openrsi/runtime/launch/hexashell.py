"""Launch the shared benchmark host with HexaShell as its selected workflow."""

import json
import os
import time

from openrsi.config.hexashell import HexaShellConfig
from openrsi.integrations.hexashell.source import activate, base_task, profile, verify_source
from openrsi.methods.registry import builtin_methods
from openrsi.runtime.artifacts import ArtifactStore
from openrsi.runtime.launch.processes import owned_process
from openrsi.utils.paths import PROJECT_ROOT


def run_from_options(args):
    config = HexaShellConfig.load(args.config)
    builtin_methods().build(config.method, context_kind="shell")
    for name in ("seed", "layout", "gpu"):
        if type(getattr(args, name)) is not int or getattr(args, name) < 0:
            raise ValueError(f"{name} must be nonnegative")
    if args.max_steps is not None and (type(args.max_steps) is not int or args.max_steps < 1):
        raise ValueError("max_steps must be positive")
    if args.task.endswith("_random"):
        raise ValueError("Use the base task name with --variant random")
    task = base_task(args.task) + ("_random" if args.variant == "random" else "")
    source = verify_source(config.source_root)
    selected = profile(config.source_root, task)
    for variable in ("HEXASHELL_JOINT_SPEED", "HEXASHELL_JOINT_ACCEL"):
        if variable in os.environ:
            raise ValueError(f"Unset {variable} to run the frozen tool motion timing")
    output = args.output.expanduser().absolute()
    command = [
        str(args.sim_python.expanduser().absolute()),
        "-u",
        "-m",
        "openrsi.cli.main",
        "serve",
        "robodojo",
        "--rollout",
        "hexashell",
        "--agent-config",
        str(args.config.expanduser().resolve()),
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
        "HexaShell",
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
        "tools": [p.name for p in selected],
        "command": command,
        "execution": "not_started",
    }
    if args.dry_run:
        return description
    if args.check:
        activate(config.source_root)
        from openrsi.integrations.hexashell.tools import Registry

        registry = Registry(config.source_root, task)
        return {
            **description,
            "commands": sorted(registry.descriptors),
            "completed": True,
            "scored": False,
        }
    if not args.sim_python.expanduser().is_file():
        raise FileNotFoundError(args.sim_python)
    layout = (
        args.data_root.expanduser()
        / f"Assets/Eval_Layout/RoboDojo/arx_x5/{args.seed}/{task}_{args.layout}.json"
    )
    if not layout.is_file():
        raise FileNotFoundError(layout)
    if not args.capture_only:
        from openrsi.integrations.hexashell.session import check_installation

        description["codex_version"] = check_installation(config)
    output.mkdir(parents=True, exist_ok=False)
    artifacts = ArtifactStore(output)
    artifacts.write("invocation.json", description)
    environment = {
        **os.environ,
        "PYTHONPATH": str(PROJECT_ROOT),
        "PYTHONNOUSERSITE": "1",
        "CUDA_VISIBLE_DEVICES": str(args.gpu),
        "ASTRA_LOG_DIR": str(output),
    }
    environment.pop("PYTHONHOME", None)
    started = time.monotonic()
    result = {"method": "hexashell", "completed": False, "scored": False, "success": None}
    try:
        with (output / "simulator.log").open("w") as log:
            with owned_process(
                command, cwd=PROJECT_ROOT, env=environment, stdout=log, stderr=log
            ) as process:
                # Bound initialization as well as the online command loop.
                returncode = process.wait(timeout=config.max_wall_seconds + 300)
        path = output / "hexashell/result.json"
        if path.is_file():
            result = json.loads(path.read_text())
        else:
            result["error"] = "Simulator did not produce a HexaShell result; see simulator.log"
        result["returncode"] = returncode
        if returncode:
            result["completed"] = False
    except BaseException as exc:
        result["error"] = {"type": type(exc).__name__, "detail": str(exc)}
        raise
    finally:
        result["total_wall_seconds"] = time.monotonic() - started
        artifacts.write("result.json", result)
    return result
