"""Own the benchmark's steppable runtime and run the configured RoboUse-RSI method."""

import os
import sys
from pathlib import Path

from robouse_rsi.integrations.benchmarks.robodojo.steppable import Environment, create_native
from robouse_rsi.runtime.hosts.kit_args import isolated_kit_arguments


def run_from_options(args):
    from robouse_rsi.config.benchmark_runtime import validate_runtime

    validate_runtime()
    if not args.capture_only and (args.rollout != "agent" or args.agent_config is None):
        raise ValueError("Steppable backend requires an agent workflow configuration")
    if args.placement_settle_steps < 1:
        raise ValueError("Placement settling must be positive")
    output = args.results_root.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    config = args.agent_config.resolve() if args.agent_config is not None else None
    experiment = None
    if not args.capture_only:
        from robouse_rsi.config.documents import load_mapping
        from robouse_rsi.config.experiment import experiment_identity
        from robouse_rsi.runtime.launch.run_paths import run_directory

        naming_config = load_mapping(config)
        experiment = {
            **naming_config.get("experiment", {}),
            "benchmark": "robodojo",
            "task": args.task,
            "seed": args.seed,
        }
        if getattr(args, "experiment_name", None):
            experiment["name"] = args.experiment_name
        output = run_directory(
            experiment_identity({**naming_config, "experiment": experiment}), output
        )
        print(f"Experiment output: {output}", flush=True)
    os.environ["ROBODOJO_ASSETS_ROOT"] = str(args.data_root.expanduser().resolve())
    os.environ["ROBODOJO_PLACEMENT_SETTLE_STEPS"] = str(args.placement_settle_steps)
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")

    with isolated_kit_arguments():
        native = create_native(
            {
                "task_name": args.task,
                "env_cfg_type": "arx_x5",
                "cuda_device": 0,
                "save_dir": str(output),
                "headless": args.headless,
                "kit_args": args.kit_args,
                "random": False,
            }
        )
    environment = Environment(native, layout=args.layout, step_limit=args.max_steps)
    try:
        environment.reset()
        if args.capture_only:
            from robouse_rsi.runtime.artifacts import ArtifactStore

            ArtifactStore(output).write("observation.json", environment.get_obs())
            return 0
        from robouse_rsi.runtime.hosts.robodojo_agent import run

        run(environment, config, output, layout=args.layout, experiment=experiment)
    finally:
        environment.close()
    return 0
