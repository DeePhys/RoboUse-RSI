from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from robouse_rsi.cli.arguments import add_run_output_arguments
from robouse_rsi.config.integrations.benchmark_runtime import simulator_python, validate_runtime
from robouse_rsi.config.runtime.cli_defaults import command_defaults, engine_model


def agent(argv=None):
    parser = argparse.ArgumentParser(
        description="Run a configured decision agent with bounded robot/tool capabilities."
    )
    parser.add_argument("--config", required=True, type=Path)
    add_run_output_arguments(
        parser, output_help="Exact run directory; otherwise allocate a named run"
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    from robouse_rsi.runtime.launch.agent import run_from_options

    return run_from_options(args)


def explore(argv=None):
    parser = argparse.ArgumentParser(
        description="Run repeated attempts with experience distillation and publication."
    )
    parser.add_argument("--config", required=True, type=Path)
    add_run_output_arguments(parser)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    from robouse_rsi.config.documents import load_mapping
    from robouse_rsi.config.orchestration.exploration import validate_exploration
    from robouse_rsi.orchestration.campaign.exploration import run_exploration
    from robouse_rsi.runtime.launch.run_paths import configured_output
    from robouse_rsi.utils.serialization import plain

    config = load_mapping(args.config)
    validate_exploration(config)
    output = configured_output(config, args)
    if not args.dry_run:
        print(f"Experiment output: {output}", file=sys.stderr, flush=True)
    result = run_exploration(config, output, dry_run=args.dry_run)
    print(json.dumps(plain(result), ensure_ascii=False, indent=2))
    return 0


def batch(argv=None):
    from robouse_rsi.config.runtime.icl_batch import ICLBatchConfig

    defaults = ICLBatchConfig()
    parser = argparse.ArgumentParser(
        description="Run independent ICL trials with configurable task, model and action horizon."
    )
    for name, converter in (
        ("episodes", int),
        ("effort", str),
        ("memory_strategy", str),
        ("horizon", int),
    ):
        parser.add_argument(name, nargs="?", type=converter, default=getattr(defaults, name))
    for name in ("task", "model", "seed", "layout", "gpu"):
        value = getattr(defaults, name)
        parser.add_argument("--" + name, type=type(value), default=value)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--template", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    from robouse_rsi.cli.output import emit
    from robouse_rsi.runtime.launch.icl_batch import run_batch

    config = ICLBatchConfig(
        **{
            name: getattr(args, name)
            for name in (
                "episodes",
                "effort",
                "memory_strategy",
                "horizon",
                "task",
                "model",
                "seed",
                "layout",
                "gpu",
            )
        }
    )
    try:
        result = run_batch(config, output=args.output, template=args.template, dry_run=args.dry_run)
    except ValueError as exc:
        parser.error(str(exc))
    if args.dry_run:
        emit(result)
        return 0
    return result


def benchmark(argv=None):
    from robouse_rsi.integrations.benchmarks.loading import BENCHMARKS

    parser = argparse.ArgumentParser(
        description="Launch a benchmark adapter in its configured interpreter."
    )
    parser.add_argument("benchmark", choices=BENCHMARKS)
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    from robouse_rsi.runtime.launch.benchmark import run_benchmark as run

    return run([args.benchmark, *args.arguments])


def build_icl_parser():
    from robouse_rsi.config.paths import CODE
    from robouse_rsi.config.paths import data_root as get_data_root
    from robouse_rsi.config.paths import results_root as get_results_root
    from robouse_rsi.runtime.launch.icl import GPU_SLOTS

    cli_defaults = command_defaults("run.icl")
    parser = argparse.ArgumentParser(description="Command-line arguments for icl.")
    parser.add_argument("task")
    parser.add_argument(
        "--provider", choices=("responses", "codex"), default=cli_defaults["provider"]
    )
    parser.add_argument("--memory-capacity", type=int)
    parser.add_argument(
        "--policy-factory", help="Optional package.module:factory for the ICL policy"
    )
    parser.add_argument("--memory-selector", help="JSON factory/settings for the memory selector")
    parser.add_argument("--prompt-files", help="JSON mapping of policy prompt names to documents")
    parser.add_argument("--task-overrides-file", type=Path, help="Per-task RoboICL settings")
    parser.add_argument(
        "--memory-strategy",
        choices=("full", "anchored"),
        default=cli_defaults["memory_strategy"],
    )
    parser.add_argument("--endpoint")
    parser.add_argument("--shots", type=int, choices=[0, 1], required=True)
    parser.add_argument(
        "--max-steps", type=int, help="Cap robot steps within the native task budget"
    )
    parser.add_argument("--seed", type=int, default=cli_defaults["seed"])
    parser.add_argument("--layout", type=int, default=cli_defaults["layout"])
    parser.add_argument(
        "--variant", choices=["standard", "random"], default=cli_defaults["variant"]
    )
    parser.add_argument("--gpu", type=int, default=cli_defaults["gpu"])
    parser.add_argument("--gpu-slot", type=int, choices=range(GPU_SLOTS))
    parser.add_argument("--model", help="CLI override; otherwise ASTRA_MODEL, then profile model")
    parser.add_argument(
        "--harness-profile",
        "--profile",
        dest="harness_profile",
        default=os.environ.get("ROBOUSE_RSI_PROFILE"),
    )
    parser.add_argument(
        "--data-root",
        default=str(get_data_root()),
        help="Directory containing Assets/ and runtime-data/",
    )
    parser.add_argument("--results-root", default=str(get_results_root()))
    parser.add_argument("--experiment-name")
    parser.add_argument(
        "--reference",
        type=Path,
        help="Explicit verified reference directory; required for tasks without a configured 1-shot bundle",
    )
    parser.add_argument("--sim-python", default=simulator_python())
    parser.add_argument(
        "--policy-python",
        default=os.environ.get("ROBOUSE_RSI_POLICY_PYTHON", str(CODE / ".venv/bin/python")),
    )
    parser.add_argument(
        "--conda-exe",
        default=os.environ.get("ROBOUSE_RSI_CONDA_EXE"),
        help="Optional conda executable for activating each interpreter's environment",
    )
    parser.add_argument("--port", type=int)
    parser.add_argument(
        "--action-horizon",
        type=int,
        default=None,
        help="Override both prediction and execution steps; few-shot needs matching reference",
    )
    parser.add_argument(
        "--reasoning-effort", choices=["low", "medium", "high", "xhigh", "max"], default=None
    )
    output_group = parser.add_mutually_exclusive_group()
    output_group.add_argument("--max-output-tokens", type=int, default=None)
    output_group.add_argument("--omit-max-output-tokens", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--capture-only",
        action="store_true",
        help="Render diagnostic only; no policy API or robot actions",
    )
    return parser


def icl(argv=None):
    parser = build_icl_parser()
    options = parser.parse_args(
        ["--dry-run" if argument == "--preflight" else argument for argument in argv]
        if argv is not None
        else None
    )
    from robouse_rsi.runtime.launch.icl import run_from_options

    return run_from_options(options)


def build_robodojo_parser() -> argparse.ArgumentParser:
    cli_defaults = command_defaults("run.robodojo")
    parser = argparse.ArgumentParser(
        description="Launch a RoboDojo simulator process; the simulator owns its main thread.",
        epilog="Native IsaacLab flags such as --headless and --device are loaded when launching the simulator.",
    )
    parser.add_argument("--task", required=True)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--layout", required=True, type=int)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--results-root", required=True, type=Path)
    parser.add_argument("--experiment-name")
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--host", default=cli_defaults["host"])
    parser.add_argument("--policy-name", default=cli_defaults["policy_name"])
    parser.add_argument(
        "--rollout",
        choices=(
            "icl",
            "policy",
            "supervised",
            "agent",
            "motion_joint",
            "motion_eef",
            "hexashell",
            "pyrualean",
            "robot_cells",
        ),
        default=cli_defaults["rollout"],
    )
    parser.add_argument(
        "--runtime-backend", choices=("eval", "steppable"), default=cli_defaults["runtime_backend"]
    )
    parser.add_argument(
        "--placement-settle-steps", type=int, default=cli_defaults["placement_settle_steps"]
    )
    parser.add_argument("--capture-only", action="store_true")
    parser.add_argument(
        "--agent-config", type=Path, help="Agent, HexaShell or PyRUA-Lean workflow configuration"
    )
    parser.add_argument(
        "--max-steps", type=int, help="Explicit test action budget, including repairs"
    )
    parser.add_argument("--window-chunks", type=int, default=cli_defaults["window_chunks"])
    parser.add_argument("--review-model", default=cli_defaults["review_model"])
    parser.add_argument(
        "--reviewer-config", type=Path, help="JSON services and screen/judge role bindings"
    )
    return parser


def robodojo(argv=None):
    from robouse_rsi.runtime.hosts.kit_args import disable_hang_dialog, normalize_native_arguments

    parser = build_robodojo_parser()
    arguments = sys.argv[1:] if argv is None else argv
    # Help must not bootstrap a GPU runtime or prompt for a simulator license.
    if "--help" in arguments or "-h" in arguments:
        parser.parse_args(arguments)
    from robouse_rsi.runtime.hosts.robodojo_imports import configure_imports

    validate_runtime()
    configure_imports("sim")
    from isaaclab.app import AppLauncher

    # IsaacLab reads sys.argv while registering flags, including during nested dispatch.
    original_argv = sys.argv
    sys.argv = [original_argv[0], *arguments]
    try:
        AppLauncher.add_app_launcher_args(parser)
        args = parser.parse_args(disable_hang_dialog(normalize_native_arguments(arguments, parser)))
        from robouse_rsi.runtime.hosts.robodojo import run_from_options

        return run_from_options(args)
    finally:
        sys.argv = original_argv


def build_supervise_parser():
    from robouse_rsi.config.orchestration.supervision import SPOTTER_PRESETS
    from robouse_rsi.config.runtime import SUPPORTED_FAMILIES

    cli_defaults = command_defaults("run.supervise")
    parser = argparse.ArgumentParser(
        description="Run a policy with screening, VLM-confirmed repairs and subsequent verification."
    )
    parser.add_argument("family", choices=SUPPORTED_FAMILIES)
    parser.add_argument(
        "episodes",
        nargs="?",
        default=cli_defaults["episodes"],
        help="TASK:SEED:EPISODE or an episode list file",
    )
    parser.add_argument("--engine", choices=("qwen", "api", "codex", "claude"), default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument(
        "--preset",
        choices=SPOTTER_PRESETS,
        help="use an original Spotter condition; incompatible algorithm overrides are rejected",
    )
    parser.add_argument("--execution", choices=("bounded", "sync"), default=None)
    parser.add_argument("--max-ahead", type=int, default=None)
    parser.add_argument("--window-chunks", type=int)
    parser.add_argument("--confirm-windows", type=int, default=None)
    parser.add_argument(
        "--no-screen", action="store_true", default=None, help="judge every eligible window"
    )
    parser.add_argument("--max-interventions", type=int)
    parser.add_argument("--action-budget", type=int, default=None)
    parser.add_argument("--plan-rounds", type=int)
    parser.add_argument("--arm", choices=("both", "treat", "ctrl"), default=cli_defaults["arm"])
    parser.add_argument("--lanes", type=int, default=cli_defaults["lanes"])
    parser.add_argument("--sim-gpus", type=int, default=cli_defaults["sim_gpus"])
    parser.add_argument("--experiment-name")
    parser.add_argument("--one-shot", action="store_true", default=None)
    parser.add_argument(
        "--learn",
        action="store_true",
        default=None,
        help="save draft lessons; never overwrite the frozen bank",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--preflight",
        action="store_true",
        help="check local inputs only, without contacting models",
    )
    mode.add_argument(
        "--dry-run", action="store_true", help="validate local inputs and print launch commands"
    )
    return parser


def supervise(argv=None):
    cli_defaults = command_defaults("run.supervise")
    parser = build_supervise_parser()
    args = parser.parse_args(argv)
    from robouse_rsi.config.orchestration.supervision import SupervisionConfig, spotter_preset
    from robouse_rsi.config.runtime import Settings
    from robouse_rsi.runtime.launch.supervision import SupervisorLoop

    overrides = {
        key: getattr(args, key)
        for key in ("family", "episodes", "arm", "lanes", "sim_gpus", "experiment_name")
    }
    try:
        preset = spotter_preset(args.preset, args.family) if args.preset else None
        supervision_overrides = {
            key: getattr(args, key)
            for key in (
                "execution",
                "max_ahead",
                "window_chunks",
                "confirm_windows",
                "max_interventions",
                "action_budget",
                "plan_rounds",
                "learn",
            )
            if getattr(args, key) is not None
        }
        if args.no_screen is not None:
            supervision_overrides["screen"] = not args.no_screen
        if preset:
            for key, value in supervision_overrides.items():
                if value != getattr(preset.supervision, key):
                    option = "no-screen" if key == "screen" else key.replace("_", "-")
                    parser.error(f"--{option} conflicts with --preset {args.preset}")
            for key in ("engine", "model", "one_shot"):
                value = getattr(args, key)
                if value is not None and value != getattr(preset, key):
                    parser.error(f"--{key.replace('_', '-')} conflicts with --preset {args.preset}")
            preset.validate_environment(os.environ)
            overrides.update(
                engine=preset.engine,
                model=preset.model,
                one_shot=preset.one_shot,
                environment={**os.environ, **preset.environment()},
            )
            if args.experiment_name is None:
                # The old family/episode default would resume a different condition's run.
                episode_name = re.sub(r"[^a-z0-9_-]", "_", Path(args.episodes).stem.lower())
                overrides["experiment_name"] = f"{args.family}_{args.preset}_{episode_name}"
            supervision = preset.supervision
        else:
            overrides["one_shot"] = bool(args.one_shot)
            if args.engine is not None:
                overrides["engine"] = args.engine
                overrides["model"] = args.model or engine_model(args.engine)
            elif args.model is not None:
                overrides["model"] = args.model
            defaults = {
                key: cli_defaults[key]
                for key in ("execution", "max_ahead", "confirm_windows", "action_budget")
            }
            supervision = SupervisionConfig(**{**defaults, **supervision_overrides})
        settings = Settings.from_env(**overrides)
        loop = SupervisorLoop(settings, supervision=supervision)
        if args.preflight:
            report = loop.preflight()
            if preset:
                report["preset"] = preset.name
                report["preset_environment"] = preset.environment()
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["ok"] else 2
        return loop.run(dry_run=args.dry_run).returncode
    except ValueError as exc:
        parser.error(str(exc))


def launch(argv=None):
    """Load a YAML/JSON recipe and start its configured RoboUse-RSI command."""

    parser = argparse.ArgumentParser(description=launch.__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="OPTION=VALUE",
        help="Override an option; values accept JSON scalars/lists or plain strings",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Print the launch recipe without starting a child"
    )
    args = parser.parse_args(argv)
    from robouse_rsi.cli.main import COMMANDS, GROUPS, SUPERVISION_COMMANDS
    from robouse_rsi.cli.output import emit
    from robouse_rsi.config.runtime.launch import LaunchConfig
    from robouse_rsi.runtime.launch.configured import run_configured

    try:
        overrides = {}
        for entry in args.set:
            key, separator, value = entry.partition("=")
            if not separator:
                raise ValueError("--set requires OPTION=VALUE")
            try:
                overrides[key] = json.loads(value)
            except json.JSONDecodeError:
                overrides[key] = value
        config = LaunchConfig.load(args.config, overrides=overrides)
        name, *operation = config.command
        if name == "launch":
            raise ValueError("A launch recipe cannot recursively launch another recipe")
        if name in GROUPS:
            valid = len(operation) == 1 and operation[0] in GROUPS[name]
        else:
            valid = not operation and name in {*COMMANDS, *SUPERVISION_COMMANDS}
        if not valid:
            raise ValueError("Unknown RoboUse-RSI command: " + " ".join(config.command))
        result = run_configured(config, dry_run=args.dry_run)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.dry_run:
        emit(result)
        return 0
    return result


def directory(argv=None):
    """Shared path allocation for shell launchers; preview never creates files."""
    parser = argparse.ArgumentParser(description="Allocate an experiment/run directory.")
    parser.add_argument("--benchmark", required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--method", required=True)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--name")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    from robouse_rsi.config.evaluation.experiment import experiment_identity
    from robouse_rsi.runtime.launch.run_paths import run_directory

    experiment_spec = {
        field_name: getattr(args, field_name)
        for field_name in ("benchmark", "task", "method", "seed", "name")
        if getattr(args, field_name) is not None
    }
    print(
        run_directory(
            experiment_identity({"experiment": experiment_spec}), args.root, dry_run=args.dry_run
        )
    )
    return 0


def campaign(argv=None):
    parser = argparse.ArgumentParser(
        description="Run exploration, freeze knowledge and evaluate in new scenes."
    )
    parser.add_argument("--config", required=True, type=Path)
    add_run_output_arguments(parser)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    from robouse_rsi.config.orchestration.campaign import load_campaign
    from robouse_rsi.orchestration.campaign.runner import run_campaign
    from robouse_rsi.runtime.launch.run_paths import configured_output

    config = load_campaign(args.config)
    output = configured_output(config, args)
    print(
        json.dumps(run_campaign(config, output, dry_run=args.dry_run), ensure_ascii=False, indent=2)
    )
    return 0
