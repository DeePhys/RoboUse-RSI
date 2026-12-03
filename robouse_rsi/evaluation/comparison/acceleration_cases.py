"""Prepare isolated native RSI episodes for RoboScope scheduling comparisons.

Both comparison arms use identical policies, prompts, budgets and per-episode
RNG. The runner decides whether the Kit policy process is private or shared and
how many simulator processes run concurrently. No episode is started here.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.paths import ICL_PRESETS
from robouse_rsi.config.runtime.launch import LaunchConfig
from robouse_rsi.utils.paths import PROJECT_ROOT, external_assets

METHODS = (
    "roboicl",
    "spotter",
    "rpent",
    "roboprobe",
    "hexashell",
    "pyrualean",
    "emerge",
    "embodied_evo",
)
POLICY_METHODS = frozenset({"spotter", "rpent", "pyrualean", "emerge"})
SAM3_METHODS = frozenset({"rpent", "hexashell", "pyrualean"})
LABELS = {
    "roboicl": "RoboICL",
    "spotter": "Spotter",
    "rpent": "RPent-HarnessVLA",
    "roboprobe": "RoboProbe",
    "hexashell": "HexaShell",
    "pyrualean": "PyRUA-Lean",
    "emerge": "EMERGE",
    "embodied_evo": "EmbodiedEvo",
}


def _integer(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")
    return value


def _path(value):
    path = Path(value).expanduser()
    return str((path if path.is_absolute() else PROJECT_ROOT / path).resolve())


def runtime_search_path(machine):
    """Resolve explicit tools and selected venv bins without changing executables."""
    values = machine.get("bin_paths", [])
    if not isinstance(values, (list, tuple)) or not all(
        isinstance(value, str) and value for value in values
    ):
        raise ValueError("bin_paths must be a list of nonempty directory paths")
    directories = list(values)
    for role, default in (
        ("sim_python", ".venvs/robodojo/bin/python"),
        ("policy_python", ".venvs/reference-policy/bin/python"),
    ):
        directories.append(str(Path(machine.get(role, PROJECT_ROOT / default)).expanduser().parent))
    absolute = []
    for value in directories:
        path = Path(value).expanduser()
        absolute.append(str((path if path.is_absolute() else PROJECT_ROOT / path).absolute()))
    return os.pathsep.join([*dict.fromkeys(absolute), os.environ.get("PATH", "")])


def _machine(values):
    defaults = {
        "sim_python": PROJECT_ROOT / ".venvs/robodojo/bin/python",
        "policy_python": PROJECT_ROOT / ".venvs/reference-policy/bin/python",
        "controller_python": sys.executable,
        "data_root": external_assets() / "data/robodojo",
        "sam3_checkpoint": external_assets() / "data/checkpoints/sam3/sam3.pt",
        "model": "gpt-6-astra",
        "reasoning_effort": "medium",
        "port_base": 19300,
        "sam3_device": "cuda",
        "case_timeout_seconds": 1800,
        "max_decisions": 20,
        "action_horizon": 10,
    }
    result = {**defaults, **dict(values)}
    result.setdefault("benchmark_root", result["data_root"])
    # Executing a venv symlink must retain its bin/python path: resolving it to
    # the base executable changes sys.prefix and loses the venv dependencies.
    for key in ("sim_python", "policy_python", "controller_python"):
        path = Path(result[key]).expanduser()
        result[key] = str((path if path.is_absolute() else PROJECT_ROOT / path).absolute())
    for key in ("data_root", "benchmark_root", "sam3_checkpoint"):
        result[key] = _path(result[key])
    _integer(result["port_base"], "port_base", 1024)
    _integer(result["max_decisions"], "max_decisions", 1)
    _integer(result["action_horizon"], "action_horizon", 1)
    if result["reasoning_effort"] not in {"low", "medium", "high", "xhigh"}:
        raise ValueError("reasoning_effort must be low, medium, high or xhigh")
    if result["sam3_device"] != "cuda":
        raise ValueError("The native code-policy SAM3 backend currently requires cuda")
    if not isinstance(result["model"], str) or not result["model"].strip():
        raise ValueError("model must be nonempty")
    if type(result["case_timeout_seconds"]) not in (int, float) or not 0 < result[
        "case_timeout_seconds"
    ] < float("inf"):
        raise ValueError("case_timeout_seconds must be positive finite seconds")
    return result


def prepare_case(
    method,
    *,
    mode,
    directory: Path,
    task: str,
    seed: int,
    layout: int,
    max_steps: int,
    socket_path: str,
    worker_id: int,
    machine: dict,
) -> dict:
    """Write a case's immutable configs and return its command/service manifest.

    ``directory`` must be absent or empty. ``env`` contains child-environment
    overrides, not a snapshot of credentials. The caller must apply ``unset_env``
    before merging these overrides. Each ``services`` entry needs the same env
    and cwd as the episode, and a successful PolicyClient.health() before launch.
    ``blocked`` is reserved for unsupported configurations; filesystem assets
    and installed dependencies are checked by the existing native launchers.
    """
    if method not in METHODS:
        raise ValueError(f"Unknown RSI method {method!r}; choose from {METHODS}")
    if mode not in {"baseline", "accelerated"}:
        raise ValueError("mode must be baseline or accelerated")
    if not isinstance(task, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", task):
        raise ValueError("task must be a RoboDojo task identifier")
    for name, value in (("seed", seed), ("layout", layout), ("worker_id", worker_id)):
        _integer(value, name)
    _integer(max_steps, "max_steps", 1)
    machine = _machine(machine)
    search_path = runtime_search_path(machine)
    port = machine["port_base"] + worker_id * 10
    if port + 1 > 65535:
        raise ValueError("worker_id exceeds the available policy port range")
    if method in POLICY_METHODS and (not isinstance(socket_path, str) or not socket_path):
        raise ValueError("A RoboScope policy socket_path is required for this method")
    directory = Path(directory).expanduser().resolve()
    if directory.exists() and (not directory.is_dir() or any(directory.iterdir())):
        raise FileExistsError(f"Case directory must be empty: {directory}")
    directory.mkdir(parents=True, exist_ok=True)
    configs = []

    def write(name, value):
        path = directory / name
        path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
        configs.append(str(path))
        return str(path)

    def source(name):
        if name.endswith(".example.json"):
            return load_mapping(external_assets() / "robouse_rsi/config" / name)
        group = "recipes" if name.startswith("experiments/") else "config"
        return load_mapping(PROJECT_ROOT / "robouse_rsi" / group / name)

    def language_model():
        settings = {"model": machine["model"]}
        if machine.get("codex_binary"):
            settings["binary"] = str(machine["codex_binary"])
        return {"adapter": "codex_structured", "settings": settings}

    def policy_service():
        return {
            "adapter": "roboscope_policy",
            "settings": {
                "socket_path": str(socket_path),
                "seed": seed,
                "task": task,
                "timeout": 900,
            },
        }

    results = directory / "results"
    env = {
        "ROBOUSE_RSI_DATA_ROOT": machine["data_root"],
        "ROBOUSE_RSI_RESULTS_ROOT": str(results),
        "ROBODOJO_ROOT": machine["benchmark_root"],
        "PYTHONPATH": str(PROJECT_ROOT),
        "PYTHONUNBUFFERED": "1",
        "PATH": search_path,
        "PYTHONNOUSERSITE": "1",
        "ROBOUSE_RSI_CODEX_MODEL": machine["model"],
    }
    if machine.get("codex_binary"):
        env["ROBOUSE_RSI_CODEX_BINARY"] = str(machine["codex_binary"])
        env["ROBOUSE_RSI_CODEX_BIN"] = str(machine["codex_binary"])
    services, limitations = [], []
    options = {
        "task": task,
        "seed": seed,
        "layout": layout,
        "data_root": machine["data_root"],
        "results_root": str(results),
        "port": 0,
        "policy_name": LABELS[method],
        "max_steps": max_steps,
        "runtime_backend": "eval",
        "headless": True,
        "enable_cameras": True,
        "kit_args": "--enable isaacsim.replicator.behavior --enable isaacsim.sensors.camera "
        "--/app/updateOrder/checkForHydraRenderComplete=1000 "
        "--/app/renderer/waitIdle=true --/app/hydraEngine/waitIdle=true",
    }
    rollout = {
        "roboicl": "icl",
        "spotter": "supervised",
        "rpent": "agent",
        "roboprobe": "motion_eef",
        "hexashell": "robot_cells",
        "pyrualean": "pyrualean",
        "emerge": "agent",
        "embodied_evo": "agent",
    }[method]
    options["rollout"] = rollout

    if method == "roboicl":
        harness = load_mapping(ICL_PRESETS / "shared_harness.json")
        harness.update(
            predict_horizon=machine["action_horizon"],
            execute_horizon=machine["action_horizon"],
            live_anchor_interval=25,
            live_anchor_count=5,
            reasoning_effort=machine["reasoning_effort"],
            max_turns=machine["max_decisions"],
            max_seconds=machine["case_timeout_seconds"],
        )
        env.update(
            ASTRA_HARNESS_CONFIG=write("harness.json", harness),
            ASTRA_LOG_DIR=str(results / "icl"),
            ASTRA_REASONING_EFFORT=machine["reasoning_effort"],
            ASTRA_TRACKING_GUARD="1",
            ASTRA_VALIDATE_RGB="1",
            ASTRA_NETWORK_MODE="direct",
            ASTRA_STREAM="1",
            ASTRA_RETRIEVABLE_HISTORY="0",
            ASTRA_API_MODE="responses",
        )
        policy = {
            "model": "icl",
            "benchmark": "robodojo",
            "host": "127.0.0.1",
            "port": port,
            "settings": {
                "model": machine["model"],
                "task_name": task,
                "seed": seed,
                "reasoning_effort": machine["reasoning_effort"],
                "provider": "codex",
                "memory_strategy": "anchored",
            },
        }
        services.append(
            {
                "command": [
                    machine["policy_python"],
                    "-m",
                    "robouse_rsi.cli.main",
                    "serve",
                    "policy",
                    "--config",
                    write("icl-policy.json", policy),
                ],
                "port": port,
                "log": str(directory / "icl-policy.log"),
            }
        )
        options["port"] = port
        limitations.append(
            "Zero-shot anchored RoboICL; native evaluator artifacts and ICL logs are retained."
        )
    elif method == "spotter":
        reviewer = {
            "services": {"model": language_model()},
            "bindings": {
                role: {
                    "service": "model",
                    "operation": "generate",
                    "profile": {"effort": machine["reasoning_effort"], "timeout": 360},
                }
                for role in ("screen", "judge")
            },
            "method": {
                "name": "window_supervision",
                "settings": {"screening": True, "screen_every": 1, "verify_repairs": True},
            },
            "supervision": {
                "window_chunks": 1,
                "confirm_windows": 2,
                "max_interventions": 2,
                "bounded": True,
            },
        }
        options.update(port=port, window_chunks=1, reviewer_config=write("reviewer.json", reviewer))
        services.append(
            {
                "command": [
                    machine["policy_python"],
                    "-m",
                    "robouse_rsi.cli.entrypoints.roboscope_bridge",
                    "--socket",
                    str(socket_path),
                    "--port",
                    str(port),
                    "--seed",
                    str(seed),
                    "--task",
                    task,
                ],
                "port": port,
                "log": str(directory / "policy-bridge.log"),
            }
        )
        limitations.append(
            "Native RoboDojo Spotter adaptation; risk/repair branches may not occur in a short episode."
        )
    elif method in {"rpent", "emerge", "embodied_evo"}:
        file = {
            "rpent": "experiments/native_tool_robodojo.yaml",
            "emerge": "experiments/emerge_policy_robodojo.yaml",
            "embodied_evo": "embodied_evo.example.json",
        }[method]
        config = source(file)
        config["services"]["model"] = language_model()
        config["services"]["environment"] = {"adapter": "attached_benchmark", "settings": {}}
        if method == "rpent":
            # Select the existing structured planner with the tracked general
            # native-tools preset. Personal local_rpent YAMLs are not inputs.
            config["agent"]["kind"] = "structured"
            config["bindings"]["operator"] = {"service": "model", "operation": "generate"}
        for binding in config["bindings"].values():
            if binding.get("service") == "model":
                binding["profile"] = {"effort": machine["reasoning_effort"], "timeout": 360}
                if method == "emerge":
                    # Retry one stalled CLI attempt within the same total call
                    # budget; both comparison arms use the identical policy.
                    binding["profile"].update(attempt_timeout=180, timeout_retries=1)
        if method in POLICY_METHODS:
            config["services"]["policy"] = policy_service()
        config.update(
            max_policy_steps=max_steps,
            max_decisions=machine["max_decisions"],
            max_tool_calls=machine["max_decisions"],
        )
        config["experiment"] = {
            "benchmark": "robodojo",
            "task": task,
            "seed": seed,
            "method": method,
        }
        config["recording"] = {
            "mode": "standard",
            "primary": "both",
            "dataset_root": str(directory / "datasets"),
        }
        prompt = config.get("agent", {}).get("policy", {})
        if prompt.get("instructions_file"):
            prompt["instructions_file"] = _path(prompt["instructions_file"])
        if method == "rpent":
            perception = config["services"]["perception"]["settings"]
            perception.update(
                python=machine["policy_python"], port=port + 1, log=str(directory / "sam3.log")
            )
            perception["settings"] = {
                "checkpoint": machine["sam3_checkpoint"],
                "device": machine["sam3_device"],
            }
            config["experience"].update(
                root=str(directory / "memory"), initialize_empty=True, mode="evaluate"
            )
            limitations.append(
                "Fresh empty RPent memory per case; outer experience learning is not evaluated."
            )
        if method == "emerge":
            limitations.append(
                "Verified-policy EMERGE preset only; the explicit multi-role orchestration preset is not selected."
            )
        if method == "embodied_evo":
            # The generic example targets Libero and denies reset. This host
            # supplies RoboDojo's native actions and rigid-scene Playground reset.
            config["agent"]["policy"]["instructions"] = source(
                "embodied_evo.robodojo.example.json"
            )["agent"]["policy"]["instructions"]
            config["code_session"].update(
                knowledge_root=str(directory / "knowledge"),
                frozen_root=str(directory / "frozen"),
                max_steps=max_steps,
                max_executions=machine["max_decisions"],
            )
            limitations.append(
                "EmbodiedEvo Playground code/knowledge loop with same-scene reset for rigid objects; no full Playground/Freeze/Test campaign is scheduled."
            )
        options["agent_config"] = write("agent.json", config)
    elif method in {"hexashell", "pyrualean"}:
        file = (
            "robot_cells.example.json"
            if method == "hexashell"
            else "experiments/pyrualean_policy_robodojo.yaml"
        )
        config = source(file)
        config.update(
            policy_python=machine["policy_python"],
            sam3_checkpoint=machine["sam3_checkpoint"],
            model=machine["model"],
            model_transport="codex",
            reasoning_effort=machine["reasoning_effort"],
            max_turns=machine["max_decisions"],
            max_wall_seconds=machine["case_timeout_seconds"],
        )
        if method == "pyrualean":
            config["services"]["policy"] = policy_service()
            config["policy"]["max_steps"] = max_steps
        options["agent_config"] = write("cells.json", config)
        limitations.append(
            "Native code cells and SAM3 remain per episode; no external project executor is substituted."
        )
    elif method == "roboprobe":
        env.update(
            L3_INSPECT_TRANSPORT="codex",
            L3_INSPECT_MODEL=machine["model"],
            L3_INSPECT_REASONING_EFFORT=machine["reasoning_effort"],
            L3_INSPECT_CODEX_DIR=str(directory / "codex"),
            L3_INSPECT_IMAGE_HORIZON="2",
            L3_INSPECT_KEEP_ALL_IMAGES="0",
            L3_INSPECT_HARD_TIMEOUT_S="360",
        )
        if machine.get("codex_binary"):
            env["L3_INSPECT_CODEX_BINARY"] = str(machine["codex_binary"])
    recipe = {
        "version": 1,
        "command": ["serve", "robodojo"],
        "python": machine["sim_python"],
        "cwd": str(PROJECT_ROOT),
        "options": options,
    }
    launch = write("launch.json", recipe)
    parsed = LaunchConfig.load(launch)
    result = {
        "method": method,
        "label": LABELS[method],
        "mode": mode,
        "task": task,
        "seed": seed,
        "layout": layout,
        "max_steps": max_steps,
        "worker_id": worker_id,
        "command": [parsed.python, "-m", "robouse_rsi.cli.main", *parsed.command_arguments()],
        "cwd": str(PROJECT_ROOT),
        "env": env,
        "results_root": str(results),
        "config_paths": configs,
        "recipe": recipe,
        "services": services,
        "requires_policy": method in POLICY_METHODS,
        "requires_sam3": method in SAM3_METHODS,
        "acceleration_scope": "shared_policy_and_scheduling"
        if method in POLICY_METHODS
        else "scheduling_only",
        "limitations": limitations,
        "unset_env": [
            "ROBODOJO_RUN_ID",
            "ROBOUSE_RSI_MOTION_OUTPUT",
            "ROBOUSE_RSI_RECORDING_ROOT",
            "ROBOUSE_RSI_EPISODE_ID",
            "ROBOUSE_RSI_NATIVE_RECORDING_ROOT",
            "ASTRA_DEMO_MANIFEST",
            "ASTRA_CAMERA_PREFLIGHT",
            "ASTRA_HARNESS_CONFIG",
            "ASTRA_LOG_DIR",
            "L3_INSPECT_ICL_ROOT",
            "L3_INSPECT_ICL_TEXT_ROOT",
        ],
    }
    write("case.json", result)
    return result
