"""RoboScope's durable queue and policy server around native RoboUse-RSI episodes.

Comparison mode uses the same policy protocol and episode seeds in both arms.
The switch also allows either arm to run independently. Baseline uses one
worker and reloads policy weights per episode; accelerated reuses weights and
overlaps independent simulators. This measures deployment throughput, not a
change to the model's numerical kernels or the upstream benchmark protocol.
"""

from __future__ import annotations

import fcntl
import hashlib
import importlib.metadata
import json
import os
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.evaluation.comparison.acceleration_cases import POLICY_METHODS, SAM3_METHODS
from robouse_rsi.utils.io.json import atomic_json
from robouse_rsi.utils.paths import PROJECT_ROOT, external_assets

KIT_VERSION = "0.8.0b33"
KIT_REVISION = "9174d1b6fb557c0285deb4b3d7d28cc66e2f4ba4"


def _selected_modes(config):
    selection = config.get("acceleration", "compare")
    if not isinstance(selection, str) or selection not in {"on", "off", "compare"}:
        raise ValueError("acceleration must be on, off, or compare")
    return {"on": ("accelerated",), "off": ("baseline",), "compare": ("baseline", "accelerated")}[
        selection
    ]


def _now():
    return datetime.now(timezone.utc).isoformat()


def load_config(path):
    from robouse_rsi.evaluation.comparison.acceleration_cases import METHODS

    config = dict(load_mapping(path))
    allowed = {
        "version",
        "output",
        "methods",
        "cases",
        "max_steps",
        "workers",
        "sam3_workers",
        "policy_workers",
        "case_timeout_seconds",
        "startup_timeout_seconds",
        "machine",
        "policy",
        "acceleration",
    }
    if set(config) - allowed:
        raise ValueError(f"Unknown acceleration options: {sorted(set(config) - allowed)}")
    if config.get("version") != 1:
        raise ValueError("acceleration configuration version must be 1")
    config.setdefault("acceleration", "compare")
    _selected_modes(config)
    config["output"] = str(Path(config["output"]).expanduser().resolve())
    config.setdefault("methods", list(METHODS))
    if not config["methods"] or len(set(config["methods"])) != len(config["methods"]):
        raise ValueError("methods must be nonempty and unique")
    if set(config["methods"]) - set(METHODS):
        raise ValueError("Unknown RSI method")
    config.setdefault("max_steps", 200)
    config.setdefault("workers", 2)
    config.setdefault("sam3_workers", 1)
    config.setdefault("policy_workers", config["workers"])
    config.setdefault("case_timeout_seconds", 1800)
    config.setdefault("startup_timeout_seconds", 600)
    for name in (
        "max_steps",
        "workers",
        "sam3_workers",
        "policy_workers",
        "case_timeout_seconds",
        "startup_timeout_seconds",
    ):
        if type(config[name]) is not int or config[name] < 1:
            raise ValueError(f"{name} must be a positive integer")
    if not config.get("cases"):
        raise ValueError("At least one explicit task/seed/layout case is required")
    seen = set()
    for case in config["cases"]:
        if set(case) != {"task", "seed", "layout"}:
            raise ValueError("Each case requires exactly task, seed, layout")
        if not isinstance(case["task"], str) or not case["task"].replace("_", "").isalnum():
            raise ValueError("Invalid task name")
        if any(type(case[k]) is not int or case[k] < 0 for k in ("seed", "layout")):
            raise ValueError("seed/layout must be nonnegative integers")
        key = (case["task"], case["seed"], case["layout"])
        if key in seen:
            raise ValueError("Duplicate task/seed/layout case")
        seen.add(key)
    machine = config.setdefault("machine", {})
    for key, default in {
        "controller_python": sys.executable,
        "sim_python": PROJECT_ROOT / ".venvs/robodojo/bin/python",
        "policy_python": PROJECT_ROOT / ".venvs/reference-policy/bin/python",
    }.items():
        machine[key] = str(Path(machine.get(key, default)).expanduser().absolute())
        if not Path(machine[key]).is_file():
            raise FileNotFoundError(machine[key])
    machine.setdefault("data_root", str(external_assets() / "data/robodojo"))
    machine.setdefault("sam3_device", "cuda")
    machine.setdefault("port_base", 19300)
    for case in config["cases"]:
        layout = (
            Path(machine["data_root"])
            / "Assets/Eval_Layout/RoboDojo/arx_x5"
            / str(case["seed"])
            / f"{case['task']}_{case['layout']}.json"
        )
        if not layout.is_file():
            raise FileNotFoundError(layout)
    policy = config.get("policy", {})
    if set(config["methods"]) & POLICY_METHODS:
        if policy.get("model") != "pi05_rlinf":
            raise ValueError("Shared inference currently requires policy.model=pi05_rlinf")
        from robouse_rsi.integrations.models.preflight import preflight_model

        preflight_model(policy["model"], policy.get("settings", {}))
    config["kit_version"] = KIT_VERSION
    config["kit_revision"] = KIT_REVISION
    return config


def _process_identity(pid):
    try:
        # Parentheses may occur in a process name, so split after its final ')'.
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return int(fields[1]), fields[19], fields[0]
    except (OSError, ValueError, IndexError):
        return None


def _descendants(pid):
    table = {}
    for path in Path("/proc").glob("[0-9]*/stat"):
        child = int(path.parent.name)
        identity = _process_identity(child)
        if identity:
            table[child] = identity
    owned, pending = {}, [pid]
    while pending:
        parent = pending.pop()
        for child, identity in table.items():
            if identity[0] == parent and child not in owned:
                owned[child] = identity[1]
                pending.append(child)
    return owned


def _signal_owned(owned, sig):
    for pid, started in owned.items():
        current = _process_identity(pid)
        if current and current[1] == started and current[2] != "Z":
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                pass


def _stop(process):
    # Native policy and Codex children create their own sessions. Snapshot exact
    # descendants before terminating the host, and guard every PID by start time.
    owned = {**getattr(process, "_robouse_rsi_descendants", {}), **_descendants(process.pid)}
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    _signal_owned(owned, signal.SIGTERM)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        living = {
            pid: started
            for pid, started in owned.items()
            if (
                (identity := _process_identity(pid))
                and identity[1] == started
                and identity[2] != "Z"
            )
        }
        if process.poll() is not None and not living:
            break
        time.sleep(0.1)
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    _signal_owned(owned, signal.SIGKILL)
    process.wait()


@contextmanager
def _process(command, log_path, *, env, cwd=PROJECT_ROOT):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("ab") as log:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        process._robouse_rsi_descendants = {}
        tracking_stopped = threading.Event()

        def track():
            while not tracking_stopped.is_set():
                process._robouse_rsi_descendants.update(_descendants(process.pid))
                if process.poll() is not None:
                    return
                tracking_stopped.wait(0.5)

        tracker = threading.Thread(target=track, daemon=True)
        tracker.start()
        try:
            yield process
        finally:
            tracking_stopped.set()
            tracker.join()
            _stop(process)


def _environment(extra=None):
    env = {
        **os.environ,
        "PYTHONUNBUFFERED": "1",
        "PYTHONNOUSERSITE": "1",
        "PYTHONPATH": str(PROJECT_ROOT),
        "JAX_PLATFORMS": "cpu",
        "OMNI_KIT_ACCEPT_EULA": "YES",
        "OMP_NUM_THREADS": "4",
    }
    env.pop("ROBODOJO_RUN_ID", None)
    env.pop("ROBOUSE_RSI_MOTION_OUTPUT", None)
    if Path("/usr/share/vulkan/icd.d/nvidia_icd.json").is_file():
        env.setdefault("VK_ICD_FILENAMES", "/usr/share/vulkan/icd.d/nvidia_icd.json")
        env.setdefault("VK_DRIVER_FILES", env["VK_ICD_FILENAMES"])
        env.setdefault("__GLX_VENDOR_LIBRARY_NAME", "nvidia")
    env.update(extra or {})
    return env


@contextmanager
def _policy(config, directory, stop):
    from roboscope_kit.client import PolicyClient

    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "policy.json"
    atomic_json(path, {**config["policy"], "metrics_path": str(directory / "metrics.jsonl")})
    # Unix socket addresses have a 108-byte limit, independent of output length.
    digest = hashlib.sha256(str(directory).encode()).hexdigest()[:16]
    address = f"/tmp/robouse-rsi-rsk-{os.getuid()}-{digest}.sock"
    if Path(address).exists():
        raise FileExistsError(f"Policy socket already exists; verify its owner: {address}")
    command = [
        config["machine"]["policy_python"],
        "-m",
        "robouse_rsi.cli.roboscope_policy",
        "--config",
        str(path),
        "--socket",
        address,
        "--load",
    ]
    started = time.monotonic()
    try:
        with _process(command, directory / "policy.log", env=_environment()) as process:
            client = PolicyClient(address, timeout_s=2, encoding="msgpack")
            try:
                deadline = time.monotonic() + config["startup_timeout_seconds"]
                while True:
                    if stop.is_set():
                        raise InterruptedError("Evaluation interrupted during policy load")
                    if process.poll() is not None:
                        raise RuntimeError(
                            f"Policy startup failed; inspect {directory / 'policy.log'}"
                        )
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"Policy startup timeout: {directory}")
                    # Kit serializes health behind load. Wait for the model-load
                    # event so timed-out polling connections do not accumulate.
                    if not (directory / "metrics.jsonl").exists():
                        stop.wait(0.2)
                        continue
                    try:
                        health = client.health()
                        if health.get("state") in {"loaded", "ready", "LOADED", "READY"}:
                            break
                        if health.get("state") == "failed":
                            raise ValueError(f"Policy failed to load: {directory / 'policy.log'}")
                    except (OSError, RuntimeError):
                        client.close()
                    stop.wait(0.2)
            finally:
                client.close()
            atomic_json(
                directory / "service.json",
                {
                    "pid": process.pid,
                    "socket_path": address,
                    "startup_seconds": time.monotonic() - started,
                    "command": command,
                },
            )
            yield address
    finally:
        Path(address).unlink(missing_ok=True)


def _native_result(root, case=None):
    """Read actual RoboUse-RSI/native scoring; absent evidence is an execution error."""
    candidates = []
    for path in sorted(root.rglob("result.json")):
        try:
            value = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if (
            not isinstance(value, dict)
            or value.get("schema_version") != "1.0"
            or not isinstance(value.get("task"), dict)
        ):
            continue
        if value.get("execution", {}).get("status") in {
            "error",
            "interrupted",
            "timed_out",
            "failed",
        }:
            return {
                "task_success": None,
                "execution_status": value["execution"]["status"],
                "termination_reason": value["execution"].get("reason"),
                "steps": value.get("metrics", {}).get("control_steps"),
                "result_path": str(path),
            }
        if isinstance(value["task"].get("success"), bool) and value.get("execution", {}).get(
            "status"
        ) in {"completed", "budget_exhausted"}:
            execution = value.get("execution", {})
            candidates.append(
                {
                    "task_success": value["task"]["success"],
                    "execution_status": execution.get("status"),
                    "termination_reason": execution.get("reason"),
                    "steps": value.get("metrics", {}).get("control_steps"),
                    "metrics": value.get("metrics", {}),
                    "result_path": str(path),
                }
            )
    if candidates:
        return candidates[-1]
    # ICL and native cells also emit the official per-layout RoboDojo result.
    for path in sorted(root.rglob("_result.json")):
        try:
            value = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(value, dict):
            continue
        details = value.get("details", {})
        if value.get("policy_error") or value.get("interrupted") or value.get("worker_error"):
            return {
                "task_success": None,
                "execution_status": "error",
                "steps": None,
                "result_path": str(path),
            }
        if not isinstance(details, dict) or len(details) != 1 or value.get("eval_time") != 1:
            continue
        episode = next(iter(details.values()))
        if (
            not isinstance(episode, dict)
            or any(episode.get(key) for key in ("policy_error", "interrupted", "worker_error"))
            or episode.get("score_kind") == "interrupted_current_state"
        ):
            continue
        if isinstance(episode.get("success"), bool):
            if case is not None and episode.get("layout_id") != case["layout"]:
                return {
                    "task_success": None,
                    "execution_status": "layout_mismatch",
                    "steps": None,
                    "result_path": str(path),
                }
            status = episode.get("execution_status", "completed")
            valid = status in {"completed", "budget_exhausted"}
            return {
                "task_success": episode["success"] if valid else None,
                "execution_status": status,
                "steps": episode.get("executed_steps"),
                "termination_reason": episode.get("termination_reason"),
                "dialogue_turns": episode.get("dialogue_turns"),
                "max_dialogue_turns": episode.get("max_dialogue_turns"),
                "result_path": str(path),
                "score_source": "robodojo_native",
            }
    return {"task_success": None, "execution_status": "recording_missing", "steps": None}


def _ensure_port_free(port):
    with socket.socket() as probe:
        # Match the HTTP server's reuse policy. TIME_WAIT from a previous case
        # is allowed; a live listener still prevents this bind.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", int(port)))


def _wait_ready(process, service, stop, timeout):
    from robouse_rsi.integrations.transport.policy import PolicyClient

    deadline = time.monotonic() + timeout
    while True:
        if stop.is_set():
            raise InterruptedError("Evaluation interrupted during service startup")
        if process.poll() is not None:
            raise RuntimeError(f"Case service exited: {service['command'][:4]}")
        try:
            client = PolicyClient(f"http://127.0.0.1:{int(service['port'])}", timeout=1)
            try:
                if client.health().get("ready") and process.poll() is None:
                    return
            finally:
                client.close()
        except (OSError, RuntimeError, ValueError):
            pass
        finally:
            if time.monotonic() > deadline:
                raise TimeoutError("Case service startup timeout")
            stop.wait(0.2)


def _case(config, method, mode, case, directory, worker, address, stop):
    from contextlib import ExitStack

    from robouse_rsi.evaluation.comparison.acceleration_cases import prepare_case

    started = time.monotonic()
    row = {
        "method": method,
        "mode": mode,
        "case": case,
        "worker": worker,
        "status": "running",
        "started_at": _now(),
        "task_success": None,
        "steps": 0,
        "directory": str(directory),
    }
    directory.mkdir(parents=True, exist_ok=False)
    try:
        with ExitStack() as stack:
            if mode == "baseline" and method in POLICY_METHODS:
                address = stack.enter_context(_policy(config, directory / "inference", stop))
            prepared = prepare_case(
                method,
                mode=mode,
                directory=directory / "config",
                max_steps=config["max_steps"],
                socket_path=address or "",
                worker_id=worker,
                machine=config["machine"],
                **case,
            )
            row["prepared"] = prepared
            atomic_json(directory / "status.json", row)
            env = _environment()
            for key in prepared.get("unset_env", []):
                env.pop(key, None)
            env.update(prepared.get("env", {}))
            for service in prepared.get("services", []):
                _ensure_port_free(service["port"])
                process = stack.enter_context(
                    _process(
                        service["command"],
                        Path(service.get("log", directory / "service.log")),
                        env={**env, **service.get("env", {})},
                        cwd=prepared.get("cwd", PROJECT_ROOT),
                    )
                )
                _wait_ready(process, service, stop, config["startup_timeout_seconds"])
            process = stack.enter_context(
                _process(
                    prepared["command"],
                    directory / "episode.log",
                    env=env,
                    cwd=prepared.get("cwd", PROJECT_ROOT),
                )
            )
            episode_started = time.monotonic()
            row["pid"] = process.pid
            atomic_json(directory / "status.json", row)
            while process.poll() is None:
                if stop.wait(0.5):
                    raise InterruptedError("Evaluation interrupted")
                if time.monotonic() - episode_started > config["case_timeout_seconds"]:
                    raise TimeoutError("Case exceeded its wall-clock budget")
            row["exit_code"] = process.returncode
            row.update(_native_result(Path(prepared["results_root"]), case))
            row["status"] = (
                "completed"
                if process.returncode == 0
                and row["execution_status"] in {"completed", "budget_exhausted"}
                else "error"
            )
    except InterruptedError as exc:
        row.update(status="interrupted", error=str(exc))
    except TimeoutError as exc:
        row.update(status="timed_out", error=str(exc))
    except Exception as exc:
        row.update(status="error", error=f"{type(exc).__name__}: {exc}")
    row.update(finished_at=_now(), elapsed_seconds=time.monotonic() - started)
    atomic_json(directory / "status.json", row)
    print(
        f"{mode}/{method}/{case['task']}-s{case['seed']}-l{case['layout']}: {row['status']}",
        flush=True,
    )
    return row


def _phase(config, method, mode, directory, stop, resume):
    from contextlib import nullcontext

    from roboscope_kit.runtime.benchmark.queue import WorkQueue
    from roboscope_kit.runtime.benchmark.schema import EvaluationRecord, WorkItem, WorkResult

    directory.mkdir(parents=True, exist_ok=True)
    workers = 1 if mode == "baseline" else min(config["workers"], len(config["cases"]))
    if method in SAM3_METHODS:
        workers = min(workers, config["sam3_workers"])
    if method in POLICY_METHODS:
        workers = min(workers, config.get("policy_workers", config["workers"]))
    queue = WorkQueue(directory / "queue")
    if resume and queue.pending_dir.exists():
        for worker in range(config["workers"]):
            queue.requeue_worker(worker)
    else:
        queue.initialize(
            [
                WorkItem(i, f"{method}-{mode}-{i}", method, case)
                for i, case in enumerate(config["cases"])
            ]
        )
    queue.start()
    started = time.monotonic()
    previous = (
        json.loads((directory / "phase.json").read_text())
        if (resume and (directory / "phase.json").exists())
        else {}
    )
    state = {
        "method": method,
        "mode": mode,
        "workers": workers,
        "status": "running",
        "started_at": _now(),
        "expected_cases": len(config["cases"]),
        "resumed": bool(previous),
        "previous_elapsed_seconds": previous.get("elapsed_seconds", 0),
    }
    atomic_json(directory / "phase.json", state)

    def work(worker, address):
        while not stop.is_set():
            claimed = queue.claim(worker)
            if claimed is None:
                return
            base = directory / "cases" / f"case-{claimed.item.ordinal:03d}"
            attempt = 1
            while (base / f"attempt-{attempt:03d}").exists():
                attempt += 1
            row = _case(
                config,
                method,
                mode,
                claimed.item.payload,
                base / f"attempt-{attempt:03d}",
                worker,
                address,
                stop,
            )
            if row["status"] == "interrupted":
                queue.requeue_worker(worker)
                return
            # Failed executions are accounted once, but excluded from benchmark scores below.
            record = EvaluationRecord(
                claimed.item.item_id,
                row["task_success"] is True,
                max(0, int(row.get("steps") or 0)),
                row["elapsed_seconds"],
                metadata=row,
            )
            queue.complete(claimed, WorkResult(claimed.item.item_id, method, worker, (record,)))

    try:
        shared = (
            _policy(config, directory / "inference", stop)
            if (mode == "accelerated" and method in POLICY_METHODS and not queue.is_drained())
            else nullcontext(None)
        )
        with shared as address, ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(work, worker, address) for worker in range(workers)]
            for future in futures:
                future.result()
        state["status"] = "interrupted" if stop.is_set() else "completed"
    except Exception as exc:
        state.update(status="error", error=f"{type(exc).__name__}: {exc}")
    state.update(
        finished_at=_now(),
        elapsed_seconds=(time.monotonic() - started) + state["previous_elapsed_seconds"],
    )
    atomic_json(directory / "phase.json", state)
    return state


def report(output):
    output = Path(output)
    snapshot = output / "config.json"
    config = json.loads(snapshot.read_text()) if snapshot.exists() else {}
    requested_modes = _selected_modes(config)
    phases = []
    comparisons = []
    run_resumed = (output / "resumed.json").exists()
    for path in sorted((output / "phases").glob("*/phase.json")):
        phase = json.loads(path.read_text())
        rows = []
        for completed in sorted((path.parent / "queue/completed").glob("*.json")):
            value = json.loads(completed.read_text())
            rows.extend(record["metadata"] for record in value["records"])
        valid = [
            row
            for row in rows
            if row["status"] == "completed" and isinstance(row["task_success"], bool)
        ]
        phase.update(
            completed_cases=len(valid),
            execution_errors=len(rows) - len(valid),
            successes=sum(row["task_success"] for row in valid),
            cases=rows,
        )
        phase["success_rate"] = phase["successes"] / len(valid) if valid else None
        elapsed = phase.get("elapsed_seconds")
        phase["episodes_per_hour"] = 3600 * len(valid) / elapsed if elapsed and valid else None
        inference, loads = [], []
        for metric_path in path.parent.rglob("inference/metrics.jsonl"):
            for line in metric_path.read_text().splitlines():
                try:
                    metric = json.loads(line)
                except ValueError:
                    continue  # A live server may be appending the final line.
                if metric.get("event") == "inference":
                    inference.append(float(metric["elapsed_s"]))
                elif metric.get("event") == "model_load":
                    loads.append(float(metric["elapsed_s"]))
        phase["policy_timing"] = {
            "calls": len(inference),
            "model_loads": len(loads),
            "model_load_seconds": sum(loads),
            "inference_total_seconds": sum(inference),
            "inference_mean_seconds": statistics.mean(inference) if inference else None,
            "inference_median_seconds": statistics.median(inference) if inference else None,
            "includes_first_inference": True,
        }
        phase["workload"] = {}
        for label, values in (
            ("control_steps", [row.get("steps") for row in valid]),
            ("llm_calls", [row.get("metrics", {}).get("llm_calls") for row in valid]),
        ):
            phase["workload"][label] = (
                sum(values) if values and all(type(value) is int for value in values) else None
            )
        phases.append(phase)
    for method in dict.fromkeys(phase["method"] for phase in phases):
        arms = {phase["mode"]: phase for phase in phases if phase["method"] == method}
        baseline, accelerated = arms.get("baseline"), arms.get("accelerated")
        eligible = bool(
            len(requested_modes) == 2
            and not run_resumed
            and baseline
            and accelerated
            and all(
                arm["status"] == "completed"
                and arm["completed_cases"] == arm["expected_cases"]
                and not arm["execution_errors"]
                and not arm.get("resumed")
                for arm in (baseline, accelerated)
            )
        )
        notes = ["single_mode_run"] if len(requested_modes) == 1 else []
        if not baseline or not accelerated:
            if len(requested_modes) == 2:
                notes.append("incomplete_pair")
        if any(arm and arm["execution_errors"] for arm in (baseline, accelerated)):
            notes.append("execution_errors")
        elif baseline and accelerated and len(requested_modes) == 2 and not eligible:
            notes.append("unfinished_or_resumed_measurement")
        if baseline and accelerated:
            for key in ("control_steps", "llm_calls"):
                before, after = baseline["workload"][key], accelerated["workload"][key]
                if before is not None and after is not None and before != after:
                    notes.append(f"{key}_differ")
        comparisons.append(
            {
                "method": method,
                "comparable": eligible,
                "speedup": baseline["elapsed_seconds"] / accelerated["elapsed_seconds"]
                if eligible
                else None,
                "time_reduction_percent": 100
                * (1 - accelerated["elapsed_seconds"] / baseline["elapsed_seconds"])
                if eligible
                else None,
                "comparison_notes": notes,
                "baseline_workload": baseline["workload"] if baseline else None,
                "accelerated_workload": accelerated["workload"] if accelerated else None,
                "baseline_success_rate": baseline["success_rate"] if baseline else None,
                "accelerated_success_rate": accelerated["success_rate"] if accelerated else None,
                "baseline_wall_seconds": baseline.get("elapsed_seconds") if baseline else None,
                "accelerated_wall_seconds": accelerated.get("elapsed_seconds")
                if accelerated
                else None,
                "accelerated_workers": accelerated["workers"] if accelerated else None,
                "baseline_policy_calls": baseline["policy_timing"]["calls"] if baseline else None,
                "accelerated_policy_calls": accelerated["policy_timing"]["calls"]
                if accelerated
                else None,
                "scope": "policy_reuse_and_scheduling"
                if method in POLICY_METHODS
                else "scheduling_only",
            }
        )
    result = {
        "schema_version": "robouse-rsi-acceleration/v1",
        "updated_at": _now(),
        "acceleration": config.get("acceleration", "compare"),
        "requested_modes": list(requested_modes),
        "measurement": "wall-clock throughput including initialization; identical Kit RPC in both arms",
        "summary": {
            "attempted_cases": sum(len(p["cases"]) for p in phases),
            "completed_cases": sum(p["completed_cases"] for p in phases),
            "execution_errors": sum(p["execution_errors"] for p in phases),
            "task_successes": sum(p["successes"] for p in phases),
            "comparable_methods": sum(c["comparable"] for c in comparisons),
        },
        "kit_version": KIT_VERSION,
        "comparisons": comparisons,
        "phases": phases,
    }
    if output.exists():
        atomic_json(output / "comparison.json", result)
    return result


def run(config, *, resume=False):
    config = {"acceleration": "compare", **config}
    modes = _selected_modes(config)
    if sys.version_info < (3, 11) or importlib.metadata.version("roboscope-kit") != KIT_VERSION:
        raise RuntimeError(f"Acceleration requires Python >=3.11 and roboscope-kit=={KIT_VERSION}")
    from robouse_rsi.evaluation.comparison.preflight import check_runtime_dependencies

    errors = check_runtime_dependencies(config["machine"], config["methods"])
    if errors:
        raise RuntimeError("Runtime preflight failed: " + json.dumps(errors))
    output = Path(config["output"])
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        snapshot = output / "config.json"
        if snapshot.exists():
            previous = {"acceleration": "compare", **json.loads(snapshot.read_text())}
            if not resume or previous != config:
                raise ValueError("Output exists; resume requires an identical configuration")
            atomic_json(
                output / "resumed.json",
                {
                    "resumed_at": _now(),
                    "comparison_note": "Scores retained; speedup disabled across interrupted runs",
                },
            )
        else:
            if any(path.name != ".lock" for path in output.iterdir()):
                raise ValueError("New evaluation output must be empty")
            atomic_json(snapshot, config)
        stop = threading.Event()
        handlers = {}
        for sig in (signal.SIGINT, signal.SIGTERM):
            handlers[sig] = signal.signal(sig, lambda *_: stop.set())
        state = {
            "status": "running",
            "pid": os.getpid(),
            "started_at": _now(),
            "active": None,
            "acceleration": config["acceleration"],
        }
        try:
            for index, method in enumerate(config["methods"]):
                # Alternate arm order to reduce a systematic time-of-day/cache bias.
                ordered_modes = modes if index % 2 == 0 else tuple(reversed(modes))
                for mode in ordered_modes:
                    phase = output / "phases" / f"{index:02d}-{method}-{mode}"
                    status_path = phase / "phase.json"
                    if (
                        resume
                        and status_path.exists()
                        and json.loads(status_path.read_text())["status"] == "completed"
                    ):
                        continue
                    if stop.is_set():
                        break
                    state["active"] = f"{method}/{mode}"
                    atomic_json(output / "status.json", state)
                    print(f"Starting {state['active']} -> {phase}", flush=True)
                    _phase(config, method, mode, phase, stop, resume)
                    report(output)
                if stop.is_set():
                    break
            final = report(output)
            expected = {(method, mode) for method in config["methods"] for mode in modes}
            completed = {
                (phase["method"], phase["mode"])
                for phase in final["phases"]
                if phase["status"] == "completed"
                and not phase["execution_errors"]
                and phase["completed_cases"] == phase["expected_cases"]
            }
            state["status"] = (
                "interrupted"
                if stop.is_set()
                else ("completed" if completed == expected else "completed_with_errors")
            )
        finally:
            state.update(finished_at=_now(), active=None)
            atomic_json(output / "status.json", state)
            for sig, handler in handlers.items():
                signal.signal(sig, handler)
        return 130 if stop.is_set() else (0 if state["status"] == "completed" else 1)
