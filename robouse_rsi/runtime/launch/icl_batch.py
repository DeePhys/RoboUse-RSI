"""Create reproducible trial inputs and execute independent ICL episodes."""

import hashlib
import json
import os
import shutil
from dataclasses import asdict
from pathlib import Path

from robouse_rsi.config.benchmark_runtime import simulator_python
from robouse_rsi.config.icl_batch import ICLBatchConfig
from robouse_rsi.config.paths import data_root
from robouse_rsi.runtime.launch.commands import launch_environment
from robouse_rsi.runtime.launch.processes import run_process
from robouse_rsi.utils.paths import PROJECT_ROOT


def build_profile(config: ICLBatchConfig, template):
    config.validate()
    profile = json.loads(Path(template).read_text())
    profile.update(
        id=f"icl-trial-{config.effort}",
        model=config.model,
        endpoint="https://codex-adapter.invalid/v1/responses",
    )
    profile.setdefault("harness_overrides", {}).update(
        reasoning_effort=config.effort,
        predict_horizon=config.horizon,
        execute_horizon=config.horizon,
        fixed_predict_horizon=True,
    )
    profile["adaptive_horizon_overrides"] = {config.task: config.horizon}
    return profile


def episode_command(config, destination, policy_python, sim_python, data):
    return [
        str(policy_python),
        "-u",
        "-m",
        "robouse_rsi.cli.main",
        "icl",
        config.task,
        "--shots",
        str(config.shots),
        "--seed",
        str(config.seed),
        "--layout",
        str(config.layout),
        "--gpu",
        str(config.gpu),
        "--profile",
        str(destination / "profile.json"),
        "--action-horizon",
        str(config.horizon),
        "--sim-python",
        str(sim_python),
        "--policy-python",
        str(policy_python),
        "--provider",
        config.provider,
        "--memory-strategy",
        config.memory_strategy,
        "--data-root",
        str(data),
        "--results-root",
        str(destination),
    ]


def run_batch(config: ICLBatchConfig, *, output=None, template=None, dry_run=False):
    config.validate()
    root = PROJECT_ROOT
    template = Path(
        template or root / "robouse_rsi/config/icl/protocols/zero_shot_b25.json"
    ).resolve()
    profile = build_profile(config, template)
    policy_python = os.environ.get("ROBOUSE_RSI_POLICY_PYTHON", str(root / ".venv/bin/python"))
    sim_python = simulator_python()
    batch_root = Path(
        output or os.environ.get("ROBOUSE_RSI_TRIAL_RESULTS_ROOT", root / "runs/batches")
    ).resolve()
    data = data_root()
    if dry_run:
        destination = batch_root / "<batch>"
        return {
            "config": asdict(config),
            "profile": profile,
            "command": episode_command(config, destination, policy_python, sim_python, data),
        }
    environment = launch_environment()
    environment["ROBOUSE_RSI_MEMORY_STRATEGY"] = config.memory_strategy
    environment["ROBOUSE_RSI_DATA_ROOT"] = str(data)
    environment["ROBOUSE_RSI_CODEX_BIN"] = (
        environment.get("ROBOUSE_RSI_CODEX_BIN") or shutil.which("codex") or "codex"
    )
    # License acceptance, credentials, and proxy settings are supplied by the caller.
    batch_root.mkdir(parents=True, exist_ok=True)
    from robouse_rsi.config.experiment import experiment_identity
    from robouse_rsi.runtime.launch.run_paths import run_directory

    identity = experiment_identity(
        {
            "experiment": {
                "benchmark": "robodojo",
                "task": config.task,
                "method": "icl-batch",
                "variant": config.memory_strategy,
                "seed": config.seed,
            }
        }
    )
    destination = run_directory(identity, batch_root)
    (destination / "profile.json").write_text(json.dumps(profile, indent=2) + "\n")
    files = sorted(
        path
        for layer in ("methods/robo_icl", "runtime", "integrations", "memory")
        for path in (root / "robouse_rsi" / layer).rglob("*.py")
    )
    provenance = {
        "memory_strategy": config.memory_strategy,
        "memory_backend": (
            "robouse_rsi.context.memory.trajectory.TrajectoryMemory"
            if config.memory_strategy == "full"
            else "robouse_rsi.methods.robo_icl.memory.AnchoredTrajectoryMemory"
        ),
        "memory_source_sha256": {
            str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in files
        },
    }
    (destination / "memory-backend.json").write_text(json.dumps(provenance, indent=2) + "\n")
    (destination / "experiment.json").write_text(
        json.dumps({**asdict(config), "template": str(template)}, indent=2) + "\n"
    )
    (destination / "experiment.txt").write_text(
        f"Independent ICL trials: {config.task}, {config.episodes} reset(s), seed {config.seed}, layout {config.layout}.\n"
        f"Provider {config.provider}, model {config.model}, effort {config.effort}.\n"
        f"Memory {config.memory_strategy}; action horizon {config.horizon}.\n"
        "Exploratory run; not an official paper reproduction. Provider system instructions differ.\n"
    )
    (batch_root / "latest-batch.txt").write_text(str(destination) + "\n")
    command = episode_command(config, destination, policy_python, sim_python, data)
    for episode in range(1, config.episodes + 1):
        print(f"Starting episode {episode}: {destination}", flush=True)
        with (destination / f"episode-{episode}.log").open("w") as log:
            try:
                code = run_process(command, cwd=root, env=environment, stdout=log, stderr=log)
            except SystemExit as exc:
                (destination / f"episode-{episode}.exit-code").write_text(str(exc.code) + "\n")
                raise
        (destination / f"episode-{episode}.exit-code").write_text(str(code) + "\n")
        print(f"Episode {episode} exited {code}", flush=True)
        if code:
            return code
    return 0
