"""Launch pinned standard HexaShell through RoboDojo's native client."""

import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.method.sections import document_path
from robouse_rsi.runtime.launch.processes import owned_process

STANDARD_COMMIT = "761ad63a0a798a090ec1dd6ecd58ba64def9ffb9"
PREVIEW_COMMIT = "d1a2a24dc4c528a652b359fd689398530ef941d8"
UPSTREAM = "https://github.com/HexaFuture/HexaShell.git"
PATHS = ("source_root", "robodojo_root", "policy_python", "sim_python")
DEFAULTS = {
    "api_base": "https://api.openai.com/v1",
    "api_key_env": "OPENAI_API_KEY",
    "sam3_url": "http://127.0.0.1:18300",
    "model": "gpt-6-astra",
    "reasoning_effort": "high",
    "max_turns": 100,
    "budget_s": 5400,
    "images_max": 90,
    "images_low": 60,
}


def load_config(path):
    path = document_path(str(path), Path.cwd())
    data = load_mapping(path)
    if set(data) - {*PATHS, *DEFAULTS}:
        raise ValueError(f"Unknown reference settings: {sorted(set(data) - {*PATHS, *DEFAULTS})}")
    config = {**DEFAULTS, **data}
    for key in PATHS:
        value = config.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{key} must name a path")
        config[key] = Path(os.path.abspath(path.parent / Path(value).expanduser()))
    for key in ("max_turns", "budget_s", "images_max", "images_low"):
        if type(config[key]) is not int or config[key] <= 0:
            raise ValueError(f"{key} must be a positive integer")
    if config["images_low"] > config["images_max"]:
        raise ValueError("images_low cannot exceed images_max")
    for key in ("api_base", "api_key_env", "sam3_url", "model", "reasoning_effort"):
        if not isinstance(config[key], str) or not config[key].strip():
            raise ValueError(f"{key} must be nonempty")
    return config


def source_record(source):
    source = Path(source)
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()
    if commit != STANDARD_COMMIT:
        raise ValueError(f"Standard HexaShell requires {STANDARD_COMMIT}; found {commit}")
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=normal"], cwd=source, text=True
    )
    if dirty.strip():
        raise ValueError("Official HexaShell source must be clean")
    return {"edition": "standard", "url": UPSTREAM, "commit": commit}


def prepare(source):
    """Prepare immutable policy source without installing dependencies or starting a model."""
    source = Path(source).absolute()
    if source.exists():
        return source_record(source)
    source.parent.mkdir(parents=True, exist_ok=True)
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(prefix=".hexashell-", dir=source.parent) as tmp:
        clone = Path(tmp) / "source"
        subprocess.run(["git", "clone", "--no-checkout", UPSTREAM, str(clone)], check=True)
        subprocess.run(["git", "checkout", "--detach", STANDARD_COMMIT], cwd=clone, check=True)
        source_record(clone)
        clone.rename(source)
    return source_record(source)


@contextmanager
def process(command, *, cwd, env, log):
    """Close only the process group created for this invocation, including partial failures."""
    children = {}
    try:
        with owned_process(command, cwd=cwd, env=env, stdout=log, stderr=log) as proc:
            try:
                yield proc
            finally:
                # The upstream sandbox starts a separate session. Retain its identity
                # before its parent exits; never discover owners through GPU IDs or names.
                children = descendants(proc.pid)
                terminate_children(children, signal.SIGTERM)
    finally:
        terminate_children(children, signal.SIGKILL)


def descendants(parent):
    rows = {}
    for path in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = path.read_text().rsplit(")", 1)[1].split()
            rows[int(path.parent.name)] = (int(fields[1]), fields[19])
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    found = {parent}
    while True:
        children = {pid for pid, (ppid, _) in rows.items() if ppid in found}
        if children <= found:
            break
        found.update(children)
    return {pid: rows[pid][1] for pid in found - {parent}}


def terminate_children(children, signum):
    for pid, started in children.items():
        try:
            fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            if fields[19] == started:
                os.kill(pid, signum)
        except (FileNotFoundError, ProcessLookupError):
            pass


def commands(config, *, task, seed, gpu, port):
    root = config["robodojo_root"]
    seed_manager = root / "env/seed_manager/seed_manager.py"
    if "ROBODOJO_LAYOUT_IDS" not in seed_manager.read_text():
        raise ValueError(
            "Apply the pinned source's scripts/patches/robodojo-layout-ids.patch first"
        )
    policy = root / "XPolicyLab/policy/HexaShell"
    if policy.resolve() != (config["source_root"] / "xpolicylab/HexaShell").resolve():
        raise ValueError("RoboDojo XPolicyLab/policy/HexaShell must link to the pinned source")
    common = {
        "port": port,
        "host": "127.0.0.1",
        "bench_name": "RoboDojo",
        "task_name": task,
        "ckpt_name": "no-checkpoint",
        "env_cfg_type": "arx_x5",
        "seed": seed,
        "policy_name": "HexaShell",
        "action_type": "joint",
        "gpu_id": gpu,
    }
    server = [
        str(config["policy_python"]),
        str(root / "XPolicyLab/setup_policy_server.py"),
        "--config_path",
        str(policy / "deploy.yml"),
        "--overrides",
        *[f"{key}={value}" for key, value in common.items()],
    ]
    client = [
        str(config["sim_python"]),
        "-u",
        str(root / "src/eval_client/main.py"),
        "--task_name",
        task,
        "--env_cfg_type",
        "arx_x5",
        "--device_id",
        str(gpu),
        "--policy_name",
        "HexaShell",
        "--port",
        str(port),
        "--host",
        "127.0.0.1",
        "--protocol",
        "ws",
        "--additional_info",
        "ckpt_name=no-checkpoint,action_type=joint",
        "--seed",
        str(seed),
        "--num_envs",
        "1",
        "--enable_cameras",
        "--headless",
        "--kit_args",
        "--enable isaacsim.replicator.behavior --enable isaacsim.sensors.camera "
        "--/app/hangDetector/enabled=false --/app/renderer/waitIdle=true",
    ]
    return server, client


def validate_result(output, *, task, seed, layout, script=False, config=None):
    files = list((output / "official").glob("*/result.json"))
    if len(files) != 1:
        raise ValueError(f"Expected exactly one native episode result, found {len(files)}")
    path = files[0]
    native = json.loads(path.read_text())
    if (native.get("task"), native.get("seed"), native.get("layout")) != (task, seed, layout):
        raise ValueError("Native task, seed or layout does not match the requested case")
    verdict = native.get("verdict", {})
    if type(verdict.get("success")) is not bool or verdict["success"] != native.get("success"):
        raise ValueError("Missing or inconsistent native simulator success verdict")
    if native.get("end") in {"gateway_error", "error"} or verdict.get("failure"):
        raise ValueError("Infrastructure ended the episode; retain it as an unscored attempt")
    settings = native["settings"]
    if not script:
        if not native.get("card", {}).get("detailed_instruction"):
            raise ValueError(
                "Missing native public task description; use RoboDojo fbfbbcb or later"
            )
        if any(
            str(error).startswith("perception unavailable:") for error in native.get("errors", [])
        ):
            raise ValueError("SAM3 perception was unavailable; this is an infrastructure attempt")
    if config is not None:
        for key in (
            "model",
            "reasoning_effort",
            "max_turns",
            "budget_s",
            "images_max",
            "images_low",
        ):
            if settings.get(key) != config[key]:
                raise ValueError(f"Native {key} differs from the requested configuration")
        if settings.get("motion") != "v2":
            raise ValueError("Native motion profile differs from v2")
    if settings["skills"] or settings["ladder"]:
        raise ValueError("RoboDojo reference requires skills=false and ladder=false")
    if bool(settings.get("script")) != script:
        raise ValueError("Scripted checks must be kept separate from model evaluation")
    return {
        "success": verdict["success"],
        "progress": verdict.get("progress"),
        "end": native["end"],
        "steps": native["step"],
        "step_limit": native["step_limit"],
        "record": str(path.relative_to(output)),
        "result_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def execute(config, *, task, variant, seed, layout, gpu, output, dry_run=False, script=None):
    if not task.isidentifier() or task.endswith("_random"):
        raise ValueError("Use a base task name and select --variant random separately")
    if variant not in {"standard", "random"} or min(seed, layout, gpu) < 0:
        raise ValueError("Invalid variant or negative seed/layout/GPU")
    source = source_record(config["source_root"])
    task = task + ("_random" if variant == "random" else "")
    output = Path(output).absolute()
    native_run_id = (
        "hexashell-" + hashlib.sha256(str(output / "official").encode()).hexdigest()[:16]
    )
    root = config["robodojo_root"]
    layout_path = root / f"Assets/Eval_Layout/RoboDojo/arx_x5/{seed}/{task}_{layout}.json"
    if not layout_path.is_file():
        raise FileNotFoundError(layout_path)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server, client = commands(config, task=task, seed=seed, gpu=gpu, port=port)
    receipt = {
        "edition": "standard",
        "source": source,
        "task": task,
        "seed": seed,
        "layout": layout,
        "model": config["model"],
        "reasoning_effort": config["reasoning_effort"],
        "protocol": {k: config[k] for k in ("max_turns", "budget_s", "images_max", "images_low")},
        "skills": False,
        "ladder": False,
        "scripted_check": script is not None,
        "native_run_id": native_run_id,
        "launcher_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "layout_sha256": hashlib.sha256(layout_path.read_bytes()).hexdigest(),
        "simulator_sources": {
            name: hashlib.sha256((root / name).read_bytes()).hexdigest()
            for name in (
                "src/eval_client/main.py",
                "env/seed_manager/seed_manager.py",
                "env/observation_manager/obs_manager.py",
                "env/description_manager/desc_manager.py",
                f"task/RoboDojo/tasks/{task}.py",
            )
        },
        "server_command": server,
        "simulator_command": client,
    }
    if dry_run:
        return {"execution": "not_started", **receipt}
    if shutil.which("ffmpeg") is None:
        raise FileNotFoundError("RoboDojo video recording requires ffmpeg on PATH")
    if not os.environ.get(config["api_key_env"]) and script is None:
        raise ValueError(f"Missing credential environment variable {config['api_key_env']}")
    output.mkdir(parents=True, exist_ok=False)
    env = {key: value for key, value in os.environ.items() if not key.startswith("HEXASHELL_")}
    env.update(
        PYTHONPATH=os.pathsep.join(map(str, (root, root / "XPolicyLab", config["source_root"]))),
        CUDA_VISIBLE_DEVICES=str(gpu),
        PYTHONUNBUFFERED="1",
        PYTHONDONTWRITEBYTECODE="1",
        EVAL_NUM="1",
        ROBODOJO_LAYOUT_IDS=str(layout),
        ROBODOJO_RUN_ID=native_run_id,
        HEXASHELL_RESULT_DIR=str(output / "official"),
        HEXASHELL_API="openai",
        HEXASHELL_API_BASE=config["api_base"],
        HEXASHELL_API_KEY_FILE=str(output / "no-key-file"),
        HEXASHELL_MODEL=config["model"],
        HEXASHELL_REASONING_EFFORT=config["reasoning_effort"],
        HEXASHELL_SKILLS="false",
        HEXASHELL_LADDER="false",
        HEXASHELL_MOTION="v2",
        HEXASHELL_SAM3_URL=config["sam3_url"],
        EVAL_ENV_TYPE="sim",
    )
    if script is not None:
        env["HEXASHELL_SCRIPT"] = str(Path(script).absolute())
    else:
        env.pop("HEXASHELL_SCRIPT", None)
    env["OPENAI_API_KEY"] = os.environ.get(config["api_key_env"], "")
    for key in ("max_turns", "budget_s", "images_max", "images_low"):
        env["HEXASHELL_" + key.upper()] = str(config[key])
    try:
        with (
            (output / "policy.log").open("wb") as policy_log,
            (output / "simulator.log").open("wb") as sim_log,
        ):
            with process(server, cwd=root, env=env, log=policy_log) as policy:
                deadline = time.monotonic() + 180
                while True:
                    if policy.poll() is not None:
                        raise RuntimeError("Official policy server stopped before readiness")
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=1):
                            break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise TimeoutError("Official policy server did not start") from None
                        time.sleep(1)
                sim_env = {
                    key: value
                    for key, value in env.items()
                    if key not in {"OPENAI_API_KEY", config["api_key_env"]}
                }
                with process(client, cwd=root, env=sim_env, log=sim_log) as simulator:
                    receipt["returncode"] = simulator.wait(timeout=config["budget_s"] * 2 + 1200)
                if receipt["returncode"] != 0:
                    raise RuntimeError(f"Native simulator exited with {receipt['returncode']}")
                receipt["native_result"] = validate_result(
                    output,
                    task=task,
                    seed=seed,
                    layout=layout,
                    script=script is not None,
                    config=config,
                )
    except BaseException as exc:
        receipt["error"] = {"type": type(exc).__name__, "message": str(exc)}
        raise
    finally:
        (output / "baseline.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt
