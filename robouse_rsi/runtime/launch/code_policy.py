"""Shared RoboDojo launch for shell-command and Python-cell policies."""

import json
import os
import re
import time

from robouse_rsi.config.experiment import experiment_identity
from robouse_rsi.config.paths import results_root
from robouse_rsi.orchestration.registry import builtin_workflows
from robouse_rsi.runtime.launch.processes import owned_process
from robouse_rsi.runtime.launch.run_paths import run_directory
from robouse_rsi.utils.paths import PROJECT_ROOT


def run(args, *, preset, config, source, check):
    shell = preset == "hexashell"
    builtin_workflows().build(config.method, context_kind="shell" if shell else "native_policy")
    if args.seed not in (0, 1, 2) or args.layout < 0 or args.gpu < 0:
        raise ValueError("Use seed 0/1/2, nonnegative layout and gpu")
    if args.max_steps is not None and args.max_steps < 1:
        raise ValueError("max_steps must be positive")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", args.task) or args.task.endswith("_random"):
        raise ValueError("Use a base task name and --variant random")
    task = args.task + ("_random" if args.variant == "random" else "")
    spec = {"benchmark": "robodojo", "task": task, "method": preset, "seed": args.seed}
    config_data = {**config.to_dict(), "experiment": spec}
    # An explicit output is exact; otherwise use the common named run allocator.
    output = (
        args.output.expanduser().absolute()
        if args.output
        else run_directory(experiment_identity(config_data), results_root(), dry_run=True)
    )
    command = [
        str(args.sim_python.expanduser().absolute()),
        "-u",
        "-m",
        "robouse_rsi.cli.main",
        "serve",
        "robodojo",
        "--rollout",
        preset,
        "--agent-config",
        str(args.config.resolve()),
        "--task",
        task,
        "--seed",
        str(args.seed),
        "--layout",
        str(args.layout),
        "--data-root",
        str(args.data_root.resolve()),
        "--results-root",
        str(output),
        "--port",
        "1",
        "--policy-name",
        preset,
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
        "output": str(output),
        "execution": "not_started",
    }
    if args.dry_run:
        return description
    dependencies = check()
    if args.check:
        return {**description, **dependencies, "completed": True, "scored": False}
    if not args.sim_python.is_file():
        raise FileNotFoundError(args.sim_python)
    layout = (
        args.data_root / f"Assets/Eval_Layout/RoboDojo/arx_x5/{args.seed}/{task}_{args.layout}.json"
    )
    if not layout.is_file():
        raise FileNotFoundError(layout)
    if not args.capture_only:
        if shell:
            from robouse_rsi.integrations.providers.codex_shell import check_installation

            check_installation(config)
        else:
            if not getattr(config, "sam3_url", None):
                config.checkpoint()
            config.endpoint()
            if not getattr(config, "sam3_url", None) and not dependencies.get("sam3_installed"):
                raise RuntimeError("Install SAM3 in policy_python")
            if config.model_transport == "http" and not os.environ.get(config.api_key_env):
                raise ValueError(f"Set {config.api_key_env}")
    output.mkdir(parents=True, exist_ok=False)
    (output / "diagnostics").mkdir()
    environment = {
        **os.environ,
        "PYTHONPATH": str(PROJECT_ROOT),
        "PYTHONNOUSERSITE": "1",
        "CUDA_VISIBLE_DEVICES": str(args.gpu),
        "ASTRA_LOG_DIR": str(output / "diagnostics"),
    }
    environment.pop("PYTHONHOME", None)
    started = time.monotonic()
    return_code = None
    error = None
    try:
        with (output / "diagnostics/simulator.log").open("w") as log:
            with owned_process(
                command, cwd=PROJECT_ROOT, env=environment, stdout=log, stderr=log
            ) as process:
                return_code = process.wait(timeout=config.max_wall_seconds + 300)
    except BaseException as exc:
        error = exc
        raise
    finally:
        from robouse_rsi.runtime.recording import ExperimentRecorder

        attached = (output / "manifest.json").exists()
        recorder = ExperimentRecorder(output, config_data, attach=attached)
        execution_status = json.loads((output / "result.json").read_text())["execution"]["status"]
        # Do not overwrite the child's final result or repeat its successful dataset export.
        if not attached or execution_status in {"running", "not_started"}:
            episode_recorder = recorder.episode()
            episode_recorder.event(
                "runtime",
                "launch.failed",
                data={"returncode": return_code, "error": type(error).__name__ if error else None},
            )
            episode_recorder.finish("infrastructure_error")
            recorder.finish("infrastructure_error")
        recorder.close()
    result = json.loads((output / "result.json").read_text())
    return {
        "output": str(output),
        "returncode": return_code,
        "wall_seconds": time.monotonic() - started,
        "completed": return_code == 0
        and result["execution"]["status"] in {"completed", "budget_exhausted"},
        "result": result,
    }
