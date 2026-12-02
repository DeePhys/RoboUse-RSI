# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""One shared launcher for ICL tasks; no API request is made by --dry-run."""

import fcntl
import hashlib
import json
import math
import os
import shutil
import signal
import socket
import subprocess
import time
import traceback
from pathlib import Path

from robouse_rsi.config.benchmark_runtime import simulator_python
from robouse_rsi.config.icl_tasks import (
    layout_path as configured_layout_path,
)
from robouse_rsi.config.icl_tasks import (
    load_profile,
    load_task,
    render_official_task_prompt,
    task_name,
    task_source,
)
from robouse_rsi.config.icl_tasks import (
    reference_path as configured_reference_path,
)
from robouse_rsi.config.paths import CODE, ICL_CONFIG_DIR
from robouse_rsi.config.paths import data_root as get_data_root
from robouse_rsi.config.paths import results_root as get_results_root
from robouse_rsi.config.reference_setting import load_reference_setting, reference_record
from robouse_rsi.context.assembly.image_budget import anchored_image_budget, reference_image_count
from robouse_rsi.integrations.benchmarks.dependencies import source_lock, verify_submodules
from robouse_rsi.integrations.providers.responses_protocol import (
    validate_api_mode,
    validate_endpoint,
)
from robouse_rsi.runtime.hosts.robodojo_imports import python_paths
from robouse_rsi.utils.hashing import file_sha256 as sha
from robouse_rsi.utils.redaction import redact

GPU_SLOTS = 2


def absolute_path(value):
    return Path(value).expanduser().absolute()


def python_path(value):
    """Accept an interpreter path or a command discoverable on PATH."""
    found = shutil.which(str(value))
    path = absolute_path(found or value)
    if not path.is_file() or not os.access(path, os.X_OK):
        raise FileNotFoundError(f"Python interpreter is not executable: {path}")
    return path


def policy_socket_ready(port):
    from robouse_rsi.integrations.transport.policy import PolicyClient

    PolicyClient(f"http://127.0.0.1:{port}").health()


def asset_preflight(data_root, layout_path):
    from robouse_rsi.integrations.benchmarks.robodojo.materials import validate_layout_visual_assets

    visual_paths = validate_layout_visual_assets(data_root, json.loads(layout_path.read_text()))
    lock = json.loads((ICL_CONFIG_DIR / "data.lock.json").read_text())["assets"]
    manifest_path = data_root / ".robouse-rsi-assets.json"
    if not manifest_path.is_file():
        # Read-only compatibility with already downloaded asset manifests.
        legacy_manifest = data_root / ".roboicl-assets.json"
        if legacy_manifest.is_file():
            manifest_path = legacy_manifest
    if not manifest_path.is_file():
        raise FileNotFoundError(
            f"Missing {manifest_path}; run python -m robouse_rsi.cli.main assets robodojo"
        )
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("repo_id") != lock["repo_id"] or manifest.get("revision") != lock["revision"]:
        raise ValueError(f"Asset dataset revision mismatch: {manifest_path}")
    scope = manifest.get("scope", "complete-tree")
    if scope == "explicit-files":
        files = manifest.get("files")
        if not isinstance(files, list) or not files:
            raise ValueError(f"Explicit asset manifest contains no files: {manifest_path}")
        checked = []
        for row in files:
            relative = Path(row.get("path", ""))
            if (
                not relative.parts
                or relative.parts[0] != "Assets"
                or relative.is_absolute()
                or ".." in relative.parts
                or type(row.get("size")) is not int
                or not isinstance(row.get("sha256"), str)
            ):
                raise ValueError(f"Invalid explicit asset record: {row}")
            path = data_root / relative
            if (
                not path.is_file()
                or path.stat().st_size != row["size"]
                or sha(path) != row["sha256"]
            ):
                raise ValueError(f"Explicit asset differs from its manifest: {path}")
            checked.append(relative.as_posix())
        selected = layout_path.relative_to(data_root).as_posix()
        if selected not in checked:
            raise ValueError(
                f"Selected layout is outside the explicit asset manifest: {layout_path}"
            )
        missing_visual = sorted(set(visual_paths) - set(checked))
        if missing_visual:
            raise ValueError(f"Visual materials are outside the asset manifest: {missing_visual}")
    elif scope != "complete-tree" or manifest.get("include") != lock["include"]:
        raise ValueError(f"Unknown or incomplete asset manifest scope: {manifest_path}")
    return {
        "manifest": str(manifest_path),
        "manifest_sha256": sha(manifest_path),
        "repo_id": lock["repo_id"],
        "revision": lock["revision"],
        "scope": scope,
        "assets_tree_sha256": manifest.get("assets_tree_sha256"),
    }


def reference_preflight(task, shots, config, ref, profile, data_root):
    """Check immutable reference provenance without simulator/HDF5 imports.

    Preparation performs source RGB/state verification; here we verify its
    content-addressed bundle/report and re-hash the source files before launch.
    The policy still performs its full manifest validation when it starts.
    """
    bundle = None
    report = {"shots": shots, "source_files": []}
    if shots:
        bundle = json.loads((ref / "train_reference_bundle.json").read_text())
        canonical = {key: value for key, value in bundle.items() if key != "sha256"}
        digest = hashlib.sha256(
            json.dumps(
                canonical,
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        ).hexdigest()
        if bundle.get("sha256") != digest:
            raise ValueError(f"TRAIN bundle content hash mismatch: {ref}")
        if bundle.get("task") != task:
            raise ValueError(f"TRAIN task {bundle.get('task')!r} does not match {task!r}")
        episodes = bundle.get("episodes", [])
        if len(episodes) != shots:
            raise ValueError(
                f"Requested {shots}-shot but TRAIN bundle contains {len(episodes)} episodes: {ref}"
            )
        expected_chunks = profile.get("train_chunk_count")
        if (
            type(expected_chunks) is not int
            or expected_chunks < 1
            or any(len(episode.get("examples", [])) != expected_chunks for episode in episodes)
        ):
            raise ValueError(
                f"TRAIN reference must contain exactly J={expected_chunks} chunks per episode: {ref}"
            )
        if bundle.get("train_chunk_count") != expected_chunks:
            raise ValueError(
                f"TRAIN bundle does not declare train_chunk_count={expected_chunks}: {ref}"
            )
        if bundle.get("prediction_horizon") != config["predict_horizon"]:
            raise ValueError(f"TRAIN bundle horizon does not match the selected protocol: {ref}")
        verification = json.loads((ref / "verification.json").read_text())
        if verification.get("passed") is not True or verification.get("source_sha256") != digest:
            raise ValueError(f"TRAIN verification is stale or failed: {ref}")
        checked_sources = set()
        for episode in episodes:
            examples = episode.get("examples", [])
            if not examples or any(
                len(example.get("action_tensor", [])) != config["predict_horizon"]
                for example in examples
            ):
                raise ValueError(f"TRAIN action chunks do not match requested horizon: {ref}")
            for example in examples:
                validate_train_actions(example["action_tensor"], config)
                if config.get("train_result_observations") and set(
                    example.get("result_prompt_images", {})
                ) != {"cam_head", "cam_left_wrist", "cam_right_wrist"}:
                    raise ValueError(f"TRAIN chunk is missing embedded result camera images: {ref}")
            source = Path(episode["source_file"]).expanduser()
            if not source.is_absolute():
                source = data_root / source
            elif not source.is_file():
                candidate = data_root / "runtime-data" / task / "train" / source.name
                if candidate.is_file():
                    source = candidate
            if episode.get("sha256") in checked_sources:
                raise ValueError(f"TRAIN bundle repeats a source episode: {source}")
            checked_sources.add(episode.get("sha256"))
            if source.is_file():
                actual = sha(source)
                if actual != episode.get("sha256"):
                    raise ValueError(f"TRAIN source SHA256 mismatch: {source}")
                report["source_files"].append(
                    {"path": str(source), "sha256": actual, "available": True}
                )
            else:
                # A portable, independently checked bundle may be replayed
                # without shipping the original HDF5.  Require the persisted
                # verification sidecar to bind the episode source hash and
                # successful source audit; if the source later appears, the
                # branch above re-hashes it and remains authoritative.
                episode_reports = verification.get("episodes", [])
                matching = [
                    item
                    for item in episode_reports
                    if item.get("source_sha256") == episode.get("sha256")
                ]
                if len(matching) != 1 or matching[0].get("passed") is not True:
                    raise FileNotFoundError(
                        f"TRAIN source is absent and verification sidecar has no passed audit: {source}"
                    )
                report["source_files"].append(
                    {
                        "path": str(source),
                        "sha256": episode.get("sha256"),
                        "available": False,
                        "status": "offline_verified_bundle",
                    }
                )
        report.update(bundle_sha256=digest, verification_sha256=sha(ref / "verification.json"))
        setting_file = profile.get("reference_setting")
        if not setting_file:
            raise ValueError("One-shot protocol must name a reference_setting manifest")
        setting = load_reference_setting(setting_file)
        locked = reference_record(setting, task)
        episode = episodes[0]
        if (
            locked["reference_horizon"] != config["predict_horizon"]
            or locked["selected_action_starts"] != episode.get("selected_action_starts")
            or locked["source"]["sha256"] != episode.get("sha256")
            or locked["source"]["episode"] != episode.get("source_episode")
            or Path(locked["source"]["install_path"]).name != Path(episode["source_file"]).name
        ):
            raise ValueError(
                f"TRAIN reference does not match locked setting {setting['id']}: {ref}"
            )
        report["reference_setting"] = {
            "id": setting["id"],
            "manifest": setting["_path"],
            "selected_action_starts": locked["selected_action_starts"],
        }
    cameras = config.get("demo_cameras", ["cam_head", "cam_left_wrist", "cam_right_wrist"])
    layout = config.get("image_layout", "triptych")
    fixed = reference_image_count(
        bundle,
        cameras=cameras,
        frame0_cameras=config.get("demo_frame0_cameras", ()),
        image_layout=layout,
        include_result_observations=config.get("train_result_observations", False),
    )
    if config.get("live_anchor_count", 0):
        report["image_budget"] = anchored_image_budget(
            fixed,
            config["live_anchor_count"],
            config.get("feedback_cameras", cameras),
            layout,
            retain_latest=config.get("live_retain_latest", False),
        )
        cap = config.get("max_context_images")
        if cap is not None and report["image_budget"]["max_total_images"] > cap:
            raise ValueError(
                f"TRAIN + LIVE worst-case image budget exceeds {cap}: {report['image_budget']}"
            )
    else:
        report["image_budget"] = {
            "train_images": fixed,
            "max_total_images": None,
            "note": "No static bound for non-anchored history; policy enforces request limits.",
        }
    return report


def validate_train_actions(rows, config):
    """Apply the LIVE numeric contract to every immutable TRAIN action row."""
    translation = config.get("max_translation_m", 0.03)
    rotation = config.get("max_rotation_rad", 0.15)
    if any(
        type(limit) not in (int, float) or not math.isfinite(limit) or limit <= 0
        for limit in (translation, rotation)
    ):
        raise ValueError("TRAIN/LIVE action norm limits must be positive finite numbers")
    for index, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != 14:
            raise ValueError(f"TRAIN action row {index} must contain 14 numbers")
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in row):
            raise ValueError(f"TRAIN action row {index} must contain finite numbers")
        for offset in (0, 7):
            if not 0 <= row[offset + 6] <= 1:
                raise ValueError(f"TRAIN action row {index} has gripper outside [0,1]")
            if (
                math.sqrt(sum(value * value for value in row[offset : offset + 3]))
                > translation + 1e-6
                or math.sqrt(sum(value * value for value in row[offset + 3 : offset + 6]))
                > rotation + 1e-6
            ):
                raise ValueError(f"TRAIN action row {index} exceeds the LIVE action norm limits")


def check(
    task,
    shots,
    seed,
    layout,
    variant,
    action_horizon=None,
    *,
    data_root=None,
    sim_python=None,
    policy_python=None,
    profile=None,
    reference=None,
    preflight_report=None,
):
    data_root = get_data_root(data_root)
    sim_python = python_path(simulator_python(explicit=sim_python))
    policy_python = python_path(
        policy_python or os.environ.get("ROBOUSE_RSI_POLICY_PYTHON", str(CODE / ".venv/bin/python"))
    )
    if profile is None:
        profile = load_profile(
            os.environ.get("ROBOUSE_RSI_PROFILE", ICL_CONFIG_DIR / "protocols/zero_shot_b25.json")
        )
    validate_api_mode(profile.get("api_mode", "responses"))
    if "endpoint" in profile:
        validate_endpoint(profile.get("api_mode", "responses"), profile["endpoint"])
    c = load_task(task)
    if profile.get("shot_count") is not None and shots != profile["shot_count"]:
        raise ValueError(f"Protocol {profile['id']} requires shots={profile['shot_count']}")
    task_horizons = profile.get("task_horizons")
    if task not in task_horizons:
        raise ValueError(f"Task-adaptive horizon profile has no entry for {task}")

    actual = task_name(task, variant)

    paths = [
        task_source(task, variant),
        configured_layout_path(data_root, task, seed, layout, variant),
        sim_python,
        policy_python,
    ]
    config = json.loads((ICL_CONFIG_DIR / "shared_harness.json").read_text())
    config.update(profile.get("harness_overrides", {}))
    # Task contracts refine the shared/protocol defaults. Keeping this last
    # makes task-specific constraints authoritative without duplicating the
    # common harness in every task file.
    config.update(c.get("harness_overrides", {}))
    config.update(predict_horizon=task_horizons[task], execute_horizon=task_horizons[task])
    document_version, document_source, document_prompt = render_official_task_prompt(c)
    config["official_task_documentation_version"] = document_version
    config["official_task_documentation_source"] = document_source
    config["official_task_prompt"] = document_prompt
    aliases = c.get("reference_instruction_aliases", {}).get(variant, [])
    if (
        not isinstance(aliases, list)
        or any(not isinstance(value, str) or not value for value in aliases)
        or len(set(aliases)) != len(aliases)
    ):
        raise ValueError(
            "reference_instruction_aliases must map variants to unique nonempty strings"
        )
    config["reference_instruction_aliases"] = aliases
    if action_horizon is not None:
        config.update(predict_horizon=action_horizon, execute_horizon=action_horizon)
    horizon = config["predict_horizon"]
    if not 1 <= horizon <= 64:
        raise ValueError("action horizon must be 1..64")
    ref = (
        absolute_path(reference)
        if reference is not None
        else configured_reference_path(data_root, task, horizon, profile["train_chunk_count"])
        if shots
        else data_root
    )
    if shots:
        paths += [ref / "train_reference_bundle.json", ref / "verification.json"]
    for p in paths:
        if not p.exists():
            if shots and p.parent == ref:
                raise FileNotFoundError(
                    f"{p}; build/import a verified J={profile['train_chunk_count']} reference"
                )
            raise FileNotFoundError(p)
    report = reference_preflight(task, shots, config, ref, profile, data_root)
    if preflight_report is not None:
        preflight_report.update(report)
    return c, actual, config, ref, paths[1]


def stop(p):
    if p is None or p.poll() is not None:
        return

    for sig, timeout in [
        (signal.SIGINT, 30),
        (signal.SIGTERM, 10),
        (signal.SIGKILL, 5),
    ]:
        try:
            os.killpg(p.pid, sig)
            p.wait(timeout=timeout)
            return
        except subprocess.TimeoutExpired:
            continue
        except ProcessLookupError:
            return


def acquire_gpu_slot(gpu, requested_slot=None, *, results_root=None):
    results_root = get_results_root(results_root)
    slots = [requested_slot] if requested_slot is not None else range(GPU_SLOTS)
    # The results directory is shared by multiple machines whose CUDA indices
    # both start at zero. Keep slot locks host-local so GPU 0 on one worker does
    # not block GPU 0 on another worker.
    lock_host = socket.gethostname()
    for slot in slots:
        lock = (results_root / f".{lock_host}.gpu{gpu}.slot{slot}.lock").open("a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
        else:
            return slot, lock

    if requested_slot is None:
        raise RuntimeError(f"Both ICL slots on GPU {gpu} are occupied")
    raise RuntimeError(f"ICL slot {requested_slot} on GPU {gpu} is occupied")


def run_from_options(args):
    """Prepare the ICL episode, launch its processes, and record the outcome."""
    if min(args.seed, args.layout, args.gpu) < 0:
        raise ValueError("seed/layout/gpu must be nonnegative")
    if args.max_steps is not None and args.max_steps < 1:
        raise ValueError("max-steps must be positive")
    if args.reference is not None and args.shots == 0:
        raise ValueError("--reference is only valid with --shots 1")

    sources = getattr(args, "prompt_files", None)
    if sources is not None:
        from robouse_rsi.config.prompt_sources import validate_prompt_files

        validate_prompt_files(json.loads(sources))
    data_root = get_data_root(args.data_root)
    results_root = absolute_path(args.results_root)
    sim_python = python_path(args.sim_python)
    policy_python = python_path(args.policy_python)
    profile_path = absolute_path(
        args.harness_profile
        or ICL_CONFIG_DIR
        / "protocols"
        / ("one_shot_j12_b12.json" if args.shots else "zero_shot_b25.json")
    )
    profile = load_profile(profile_path)
    args.model = args.model or os.environ.get("ASTRA_MODEL") or profile.get("model", "gpt-6-astra")
    if args.memory_capacity is not None:
        if args.memory_strategy != "anchored" or args.memory_capacity < 1:
            raise ValueError("memory-capacity requires anchored memory and a positive integer")
        profile.setdefault("harness_overrides", {})["live_anchor_count"] = args.memory_capacity
    if args.memory_strategy == "full":
        profile.setdefault("harness_overrides", {}).update(
            live_anchor_count=0, live_retain_latest=False
        )
    if args.endpoint:
        profile["endpoint"] = args.endpoint
    selector = getattr(args, "memory_selector", None)
    if selector is not None:
        from robouse_rsi.config.memory_selection import validate_selector

        validate_selector({"selector": json.loads(selector)}, protocol="trajectory")
    api_mode = profile.get("api_mode", "responses")
    if profile.get("launch_blocked_reason") and not (args.dry_run or args.capture_only):
        raise RuntimeError(
            "Provider profile is launch-blocked: " + profile["launch_blocked_reason"]
        )
    conda_exe = python_path(args.conda_exe) if args.conda_exe else None

    preflight_report = {}
    c, task, config, reference, layout_path = check(
        args.task,
        args.shots,
        args.seed,
        args.layout,
        args.variant,
        args.action_horizon,
        data_root=data_root,
        sim_python=sim_python,
        policy_python=policy_python,
        profile=profile,
        reference=args.reference,
        preflight_report=preflight_report,
    )
    asset_report = asset_preflight(data_root, layout_path)

    if args.reasoning_effort is not None:
        config["reasoning_effort"] = args.reasoning_effort
    if args.max_output_tokens is not None:
        if not 256 <= args.max_output_tokens <= 65536:
            raise ValueError("max-output-tokens must be 256..65536")
        config["max_output_tokens"] = args.max_output_tokens
    if args.omit_max_output_tokens:
        config.pop("max_output_tokens", None)
    effort = config.get("reasoning_effort", "xhigh")
    with socket.socket() as s:
        s.bind(("127.0.0.1", args.port or 0))
        port = s.getsockname()[1]

    from robouse_rsi.config.experiment import experiment_identity
    from robouse_rsi.runtime.launch.run_paths import run_directory

    experiment = {
        "benchmark": "robodojo",
        "task": args.task,
        "method": "icl",
        "seed": args.seed,
        "variant": "full"
        if args.memory_strategy == "full"
        else f"anchor{config.get('live_anchor_interval', 25)}",
    }
    if getattr(args, "experiment_name", None):
        experiment["name"] = args.experiment_name
    identity = experiment_identity({"experiment": experiment})
    output = run_directory(identity, results_root, dry_run=args.dry_run)
    # Native benchmark products need uniqueness across experiment groups too.
    run_id = identity["name"] + "--" + output.name

    policy_environment = _policy_environment(
        args,
        profile=profile,
        data_root=data_root,
        results_root=results_root,
        run_id=run_id,
        output=output,
        effort=effort,
        reference=reference,
    )
    server, client = _launch_commands(
        args,
        policy_python=policy_python,
        sim_python=sim_python,
        port=port,
        task=task,
        data_root=data_root,
        results_root=results_root,
        effort=effort,
    )
    record = {
        "experiment": experiment,
        "arguments": redact(vars(args)),
        "memory_strategy": args.memory_strategy,
        "memory_backend": (
            "robouse_rsi.context.memory.trajectory.TrajectoryMemory"
            if selector or args.memory_strategy == "full"
            else "robouse_rsi.methods.robo_icl.memory.AnchoredTrajectoryMemory"
        ),
        "memory_selector": json.loads(selector) if selector else None,
        "provider": args.provider,
        "robodojo_task": task,
        "layout_file": str(layout_path),
        "layout_sha256": sha(layout_path),
        "harness": config,
        "demo_manifest": policy_environment.get("ASTRA_DEMO_MANIFEST"),
        "server_command": server,
        "client_command": client,
        "output": str(output),
        "data_root": str(data_root),
        "results_root": str(results_root),
        "upstream_lock_sha256": sha(source_lock()),
        "sim_python": str(sim_python),
        "policy_python": str(policy_python),
        "conda_exe": str(conda_exe) if conda_exe else None,
        "harness_profile": profile,
        "harness_profile_file": str(profile_path),
        "harness_profile_sha256": sha(profile_path),
        "provider_api_mode": api_mode,
        "provider_endpoint": policy_environment.get("ASTRA_ENDPOINT"),
        "provider_stream": policy_environment["ASTRA_STREAM"] == "1",
        "provider_http_backend": "python-urllib",
        "source_manifest_sha256": sha(CODE / "RELEASE_MANIFEST.json")
        if (CODE / "RELEASE_MANIFEST.json").is_file()
        else None,
        "reference_preflight": preflight_report,
        "asset_preflight": asset_report,
    }
    if args.dry_run:
        record["upstream"] = verify_submodules()
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return 0

    record["upstream"] = verify_submodules()

    if args.capture_only:
        policy_environment.update(
            ASTRA_CAMERA_PREFLIGHT=str(output / "capture"),
        )

    if not args.capture_only and args.provider == "responses":
        for k in ["ASTRA_API_KEY", "ASTRA_ENDPOINT"]:
            if not policy_environment.get(k):
                raise ValueError(f"Supply {k} externally")

    results_root.mkdir(parents=True, exist_ok=True)
    gpu_slot, lock = acquire_gpu_slot(args.gpu, args.gpu_slot, results_root=results_root)
    record["gpu_slot"] = gpu_slot

    from robouse_rsi.runtime.recording import ExperimentRecorder

    recording = ExperimentRecorder(
        output,
        {"harness": config, **record},
        mode=os.environ.get("ROBOUSE_RSI_RECORDING_MODE", "standard"),
        metadata=record,
    )
    episode = recording.episode()
    workspace = episode.workspace
    harness_path = workspace / "harness.json"
    harness_path.write_text(json.dumps(config, indent=2))
    policy_environment.update(
        ROBOUSE_RSI_RECORDING_ROOT=str(output),
        ROBOUSE_RSI_EPISODE_ID=episode.episode_id,
        ASTRA_HARNESS_CONFIG=str(harness_path),
        ASTRA_LOG_DIR=str(workspace / "astra"),
    )
    benchmark_result = None

    def wrapped(interpreter, cmd):
        if conda_exe is None:
            return cmd
        return [
            str(conda_exe),
            "run",
            "--no-capture-output",
            "--prefix",
            str(interpreter.parent.parent),
            *cmd,
        ]

    simulator_environment = _simulator_environment(policy_environment, sim_python)
    policy_environment["PATH"] = (
        str(policy_python.parent) + os.pathsep + policy_environment.get("PATH", "")
    )

    policy_process = simulator_process = None
    status = "failed"
    returncode = 1
    signal.signal(
        signal.SIGTERM,
        lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()),
    )
    print(f"Run: {output}", flush=True)

    try:
        if not args.capture_only:
            with (workspace / "server.log").open("w") as log:
                policy_process = subprocess.Popen(
                    wrapped(policy_python, server),
                    cwd=CODE,
                    env=policy_environment,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )

            deadline = time.monotonic() + 300
            while True:
                if policy_process.poll() is not None:
                    raise RuntimeError(
                        f"Policy exited {policy_process.returncode}; see {output}/server.log"
                    )
                try:
                    policy_socket_ready(port)
                    break
                except (OSError, RuntimeError) as exc:
                    if time.monotonic() > deadline:
                        raise TimeoutError("Policy startup exceeded 300 seconds") from exc
                    time.sleep(1)

        with (workspace / "client.log").open("w") as log:
            simulator_process = subprocess.Popen(
                wrapped(sim_python, client),
                cwd=CODE,
                env=simulator_environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        while simulator_process.poll() is None:
            if policy_process is not None and policy_process.poll() is not None:
                # Let the evaluator receive the RPC disconnect and score eligible state.
                try:
                    simulator_process.wait(timeout=60)
                except subprocess.TimeoutExpired as exc:
                    raise RuntimeError(
                        "Policy server terminated; evaluator did not finalize within 60 seconds"
                    ) from exc
            time.sleep(1)

        returncode = simulator_process.returncode
        record["client_returncode"] = returncode
        status = "client_exited" if returncode == 0 else "failed"
        if args.capture_only:
            probe = output / "capture/capture_probe.json"
            if probe.exists():
                rows = json.loads(probe.read_text())
                observed = [r for r in rows if r["route"] == "observation"]
                if len(observed) != 30 or any(
                    r["max"] == 0 or r["shape"] != [480, 640, 3] for r in observed
                ):
                    raise RuntimeError("Camera probe invalid")
                returncode = 0
                status = "capture_complete_no_api"
            else:
                raise RuntimeError("Capture-only run did not produce camera probe")
        elif returncode == 0:
            result_path = (
                results_root
                / "eval_result/RoboDojo"
                / task
                / "ICL/arx_x5"
                / f"{args.seed}_action_type=ee"
                / run_id
                / "_result.json"
            )
            if not result_path.exists():
                raise RuntimeError("Client exited without scored result; see client.log")
            result = json.loads(result_path.read_text())
            details = list(result.get("details", {}).values())
            if len(details) != 1 or details[0].get("layout_id") != args.layout:
                raise RuntimeError("Scored result does not match the selected single layout")
            benchmark_result = result
            from robouse_rsi.runtime.recording import collect_native_video

            collect_native_video(episode, result_path.parent)
            episode.event("benchmark", "result.received", data={"native_result": result})
            status = "scored_with_error" if result.get("policy_error") else "scored"
    except KeyboardInterrupt:
        status = "interrupted"
        returncode = 130
    except Exception as exc:
        status = "failed"
        returncode = 1
        episode.event(
            "runtime",
            "experiment.failed",
            data={
                "error_type": type(exc).__name__,
                "message": str(exc),
                "traceback": traceback.format_exc(),
                "client_returncode": simulator_process.poll()
                if simulator_process is not None
                else None,
                "policy_returncode": policy_process.poll() if policy_process is not None else None,
            },
        )
        raise
    finally:
        stop(simulator_process)
        stop(policy_process)
        details = list((benchmark_result or {}).get("details", {}).values())
        verdict = {
            "success": details[0].get("success") if len(details) == 1 else None,
            "score": (benchmark_result or {}).get("score"),
            "native_result": benchmark_result,
        }
        episode.finish(
            status,
            verdict=verdict,
            source="robodojo.native_evaluator" if benchmark_result else None,
            metrics={"returncode": returncode},
        )
        recording.finish(status)
        recording.close()

    print(f"{status}: {output}", flush=True)
    return returncode


def _simulator_environment(policy_environment, sim_python):
    simulator_environment = policy_environment.copy()
    simulator_environment["PYTHONPATH"] = os.pathsep.join(python_paths("sim"))
    simulator_environment["PATH"] = (
        str(sim_python.parent) + os.pathsep + simulator_environment.get("PATH", "")
    )
    # Some Isaac Sim installations need an explicit libstdc++ preload; leave
    # the choice to the installation instead of assuming a Conda layout.
    if os.environ.get("ROBOUSE_RSI_SIM_LD_PRELOAD"):
        simulator_environment["LD_PRELOAD"] = os.environ["ROBOUSE_RSI_SIM_LD_PRELOAD"]
    icd = "/etc/vulkan/icd.d/nvidia_icd.json"
    if Path(icd).exists():
        simulator_environment.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)

    return simulator_environment


def _policy_environment(
    args, *, profile, data_root, results_root, run_id, output, effort, reference
):
    selector = getattr(args, "memory_selector", None)
    if selector is not None:
        from robouse_rsi.config.memory_selection import validate_selector

        validate_selector({"selector": json.loads(selector)}, protocol="trajectory")
    api_mode = profile.get("api_mode", "responses")
    policy_environment = os.environ.copy()
    policy_environment.pop("ROBOUSE_RSI_POLICY_PROMPT_FILES", None)
    sources = getattr(args, "prompt_files", None)
    if sources is not None:
        policy_environment["ROBOUSE_RSI_POLICY_PROMPT_FILES"] = sources
    policy_environment.pop("ROBOUSE_RSI_MEMORY_SELECTOR", None)
    if selector is not None:
        policy_environment["ROBOUSE_RSI_MEMORY_SELECTOR"] = selector
    policy_environment["ROBOUSE_RSI_CODEX_MODEL"] = args.model
    if profile.get("endpoint") is not None:
        # A selected profile is authoritative. In particular, do not inherit a
        # /v1/responses endpoint from a shell credential file for a Chat model.
        policy_environment["ASTRA_ENDPOINT"] = profile["endpoint"]
    for key in [
        "ASTRA_DEMO_MANIFEST",
        "ASTRA_CAMERA_PREFLIGHT",
        "ROBODOJO_FATAL_RESTART_COUNT",
        "ASTRA_HARNESS_CONFIG",
        "ASTRA_LOG_DIR",
        "ASTRA_OMIT_MAX_OUTPUT_TOKENS",
    ]:
        policy_environment.pop(key, None)

    policy_environment.update(
        ROBOUSE_RSI_DATA_ROOT=str(data_root),
        ROBOUSE_RSI_RESULTS_ROOT=str(results_root),
        ROBODOJO_RUN_ID=run_id,
        ASTRA_HARNESS_CONFIG=str(output / "harness.json"),
        ASTRA_LOG_DIR=str(output / "astra"),
        ASTRA_REASONING_EFFORT=effort,
        ASTRA_API_MODE=api_mode,
        ASTRA_TRACKING_GUARD="1",
        ASTRA_VALIDATE_RGB="1",
        ASTRA_NETWORK_MODE="direct",
        ASTRA_STREAM="1",
        ASTRA_RETRIEVABLE_HISTORY="0",
        PYTHONPATH=os.pathsep.join(python_paths("policy")),
        PYTHONNOUSERSITE="1",
        PYTHONUNBUFFERED="1",
        OMNI_KIT_ALLOW_ROOT="1",
        CUDA_VISIBLE_DEVICES=str(args.gpu),
    )
    if args.shots:
        policy_environment["ASTRA_DEMO_MANIFEST"] = str(reference / "train_reference_bundle.json")

    return policy_environment


def _launch_commands(
    args, *, policy_python, sim_python, port, task, data_root, results_root, effort
):
    server = [
        str(policy_python),
        "-u",
        "-m",
        "robouse_rsi.cli.main",
        "serve",
        "icl",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--model",
        args.model,
        "--task",
        task,
        "--seed",
        str(args.seed),
        "--reasoning-effort",
        effort,
        "--provider",
        args.provider,
        "--memory-strategy",
        args.memory_strategy,
    ]
    if getattr(args, "policy_factory", None):
        server += ["--policy-factory", args.policy_factory]
    client = [
        str(sim_python),
        "-u",
        "-m",
        "robouse_rsi.cli.main",
        "serve",
        "robodojo",
        "--policy-name",
        "ICL",
        "--rollout",
        "icl",
        "--task",
        task,
        "--seed",
        str(args.seed),
        "--layout",
        str(args.layout),
        "--data-root",
        str(data_root),
        "--results-root",
        str(results_root),
        "--port",
        str(port),
        "--host",
        "127.0.0.1",
        "--enable_cameras",
        "--headless",
        "--kit_args",
        "--enable isaacsim.replicator.behavior --enable isaacsim.sensors.camera",
    ]
    if args.max_steps is not None:
        client += ["--max-steps", str(args.max_steps)]
    if args.capture_only:
        client.append("--capture-only")
        server = []
    return server, client
