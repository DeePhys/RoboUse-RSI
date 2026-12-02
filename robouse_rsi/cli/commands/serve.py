"""CLI command handlers for serve; no domain implementation lives here."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from robouse_rsi.config.cli_defaults import command_default


def environment(argv=None):
    from robouse_rsi.runtime.launch.commands import exec_environment as run

    return run(list(sys.argv[1:] if argv is None else argv))


def health(argv=None):
    from robouse_rsi.integrations.transport.health import http_ready
    from robouse_rsi.runtime.launch.ports import wait_for_port

    parser = argparse.ArgumentParser(
        description="Check service readiness or wait for a free bind address."
    )
    commands = parser.add_subparsers(dest="operation", required=True)
    http = commands.add_parser("http")
    http.add_argument("url")
    http.add_argument(
        "--timeout", type=float, default=command_default("serve.health.http", "timeout")
    )
    port = commands.add_parser("port")
    port.add_argument("host")
    port.add_argument("port", type=int)
    port.add_argument(
        "--timeout", type=float, default=command_default("serve.health.port", "timeout")
    )
    args = parser.parse_args(argv)
    if args.operation == "http":
        return 0 if http_ready(args.url, args.timeout) else 1
    try:
        wait_for_port(args.host, args.port, args.timeout)
    except (ValueError, TimeoutError) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


def build_icl_parser():
    parser = argparse.ArgumentParser(description="Command-line arguments for serve icl.")
    parser.add_argument(
        "--policy-factory", help="Optional package.module:factory for the ICL policy"
    )
    parser.add_argument("--host", default=command_default("serve.icl", "host"))
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--model", required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument(
        "--reasoning-effort", default=command_default("serve.icl", "reasoning_effort")
    )
    parser.add_argument(
        "--provider",
        choices=("responses", "codex"),
        default=command_default("serve.icl", "provider"),
    )
    parser.add_argument(
        "--memory-strategy",
        choices=("full", "anchored"),
        default=command_default("serve.icl", "memory_strategy"),
    )
    return parser


def icl(argv=None):
    parser = build_icl_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.launch.policy import run_icl_from_options as run_from_options

    return run_from_options(options)


def build_pi05_parser():
    parser = argparse.ArgumentParser(description="Command-line arguments for serve pi05.")
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--host", default=command_default("serve.pi05", "host"))
    parser.add_argument("--port", type=int, default=command_default("serve.pi05", "port"))
    parser.add_argument("--device", default=command_default("serve.pi05", "device"))
    return parser


def pi05(argv=None):
    parser = build_pi05_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.launch.model_servers import run_pi05 as run_from_options

    return run_from_options(options)


def build_policy_parser():
    parser = argparse.ArgumentParser(description="Command-line arguments for policy.")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def policy(argv=None):
    parser = build_policy_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.launch.policy import run_from_options

    return run_from_options(options)


def quota(argv=None):
    from robouse_rsi.integrations.providers.quota import quota_blocked

    parser = argparse.ArgumentParser(
        description="Classify a provider error file using shell exit status."
    )
    parser.add_argument("record", type=Path)
    args = parser.parse_args(argv)
    try:
        record = json.loads(args.record.read_text())
        return 0 if quota_blocked(record) else 1
    except (OSError, ValueError, AttributeError):
        return 1


def build_robocasa_parser() -> argparse.ArgumentParser:
    from robouse_rsi.config.control.robocasa import DEFAULT_PORT, DEFAULT_RENDER_SIZE

    parser = argparse.ArgumentParser(description="Command-line arguments for serve robocasa.")
    parser.add_argument("--host", default=command_default("serve.robocasa", "host"))
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument(
        "--port-tries",
        type=int,
        default=command_default("serve.robocasa", "port_tries"),
        help="how many consecutive ports to try before giving up (8410 then 8411, ...)",
    )
    parser.add_argument("--anchors-jsonl", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--run-id", default=command_default("serve.robocasa", "run_id"))
    parser.add_argument(
        "--log",
        type=Path,
        default=None,
        help="call log (one JSON line per RPC); default <output-dir>/env_service_calls.jsonl",
    )
    parser.add_argument(
        "--policy-endpoint",
        default=None,
        help="Cosmos generation server, e.g. http://127.0.0.1:9000 (used by call_cosmos)",
    )
    parser.add_argument("--render-size", type=int, default=DEFAULT_RENDER_SIZE)
    parser.add_argument(
        "--step-budget-scale",
        type=float,
        default=command_default("serve.robocasa", "step_budget_scale"),
        help="multiplier on TASK_MAX_STEPS. Scaled results are not comparable to the official benchmark, only within the batch.",
    )
    parser.add_argument(
        "--policy-family",
        default=command_default("serve.robocasa", "policy_family"),
        choices=["cosmos", "pi05"],
        help="policy family: sets chunk length (32/16 vs 50/25), action dimension (7 vs 12), best-of-K (4 vs 1)",
    )
    parser.add_argument(
        "--debug-resets",
        type=int,
        default=command_default("serve.robocasa", "debug_resets"),
        help="max model-side rollbacks (debug only). 0 = off, the model has no reset ability.",
    )
    parser.add_argument(
        "--cuda-device",
        type=int,
        default=None,
        help="physical CUDA ordinal to pin MuJoCo EGL rendering and torch to",
    )
    parser.add_argument(
        "--parent-watch",
        action="store_true",
        help="watch the parent process via the stdin pipe and exit when it dies",
    )
    return parser


def robocasa(argv=None):
    parser = build_robocasa_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.hosts.robocasa import run_from_options

    return run_from_options(options)


def build_robotwin_parser() -> argparse.ArgumentParser:
    from robouse_rsi.runtime.hosts.robotwin import (
        DEFAULT_INSTRUCTION_TYPE,
        DEFAULT_PI0_STEP,
        DEFAULT_POLICY_CHUNK_HINT,
        DEFAULT_PORT,
        DEFAULT_ROBOTWIN_ROOT,
        DEFAULT_SEED_CACHE_DIR,
        DEFAULT_TASK_CONFIG,
        FRAME_SIZE,
        OFFICIAL_ST_SEED_BASE,
        TASK_CONFIGS,
    )

    parser = argparse.ArgumentParser(
        description="Command-line arguments for serve robotwin.".split("\n")[0]
    )
    # -- shared with env_service.py / env_service_robodojo.py --------------
    parser.add_argument("--host", default=command_default("serve.robotwin", "host"))
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument(
        "--port-tries", type=int, default=command_default("serve.robotwin", "port_tries")
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--run-id", default=command_default("serve.robotwin", "run_id"))
    parser.add_argument(
        "--log",
        type=Path,
        default=None,
        help="call log; default <output-dir>/env_service_calls.jsonl",
    )
    parser.add_argument(
        "--policy-endpoint",
        default=None,
        help="openpi websocket policy server, ws://host:port (http:// and bare host:port accepted)",
    )
    parser.add_argument(
        "--policy-family",
        default=command_default("serve.robotwin", "policy_family"),
        choices=["pi05"],
    )
    parser.add_argument(
        "--step-budget-scale",
        type=float,
        default=command_default("serve.robotwin", "step_budget_scale"),
    )
    parser.add_argument(
        "--cuda-device",
        type=int,
        default=None,
        help="physical GPU; exported as CUDA_VISIBLE_DEVICES (+ Vulkan pin) "
        "before sapien is imported",
    )
    parser.add_argument("--parent-watch", action="store_true")
    parser.add_argument(
        "--debug-resets", type=int, default=command_default("serve.robotwin", "debug_resets")
    )  # accepted, ignored
    parser.add_argument("--render-size", type=int, default=FRAME_SIZE)  # accepted, ignored
    parser.add_argument("--anchors-jsonl", type=Path, default=None)  # accepted, ignored
    # -- RoboTwin-only ------------------------------------------------------
    parser.add_argument(
        "--robotwin-root",
        type=Path,
        default=Path(os.environ.get("ROBOTWIN_ROOT", DEFAULT_ROBOTWIN_ROOT)),
    )
    parser.add_argument(
        "--task-config",
        choices=list(TASK_CONFIGS),
        default=os.environ.get("ROBOTWIN_TASK_CONFIG", DEFAULT_TASK_CONFIG),
    )
    parser.add_argument(
        "--instruction-type", default=DEFAULT_INSTRUCTION_TYPE, choices=["seen", "unseen"]
    )
    parser.add_argument(
        "--pi0-step",
        type=int,
        default=DEFAULT_PI0_STEP,
        help="actions executed per chunk = reply[:pi0_step] (deploy_policy.yml: 50)",
    )
    parser.add_argument(
        "--policy-chunk",
        type=int,
        default=DEFAULT_POLICY_CHUNK_HINT,
        help="assumed chunk length before the first reply (reporting only)",
    )
    parser.add_argument(
        "--seed-source",
        choices=["cache", "expert"],
        default=os.environ.get("ROBOTWIN_SEED_SOURCE", "expert"),
    )
    parser.add_argument(
        "--seed-cache",
        type=Path,
        default=Path(os.environ["ROBOTWIN_SEED_CACHE"])
        if os.environ.get("ROBOTWIN_SEED_CACHE")
        else None,
        help="one explicit cache file (overrides --seed-cache-dir lookup)",
    )
    parser.add_argument(
        "--seed-cache-dir",
        type=Path,
        default=Path(os.environ.get("ROBOTWIN_SEED_CACHE_DIR", DEFAULT_SEED_CACHE_DIR)),
    )
    parser.add_argument(
        "--st-seed-base",
        type=int,
        default=OFFICIAL_ST_SEED_BASE,
        help="--seed-source expert only: first seed = base * (1 + seed)",
    )
    parser.add_argument(
        "--telemetry-schema",
        choices=["robotwin", "robodojo"],
        default=os.environ.get("ROBOTWIN_TELEMETRY_SCHEMA", "robotwin"),
    )
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument(
        "--selftest-task", default=command_default("serve.robotwin", "selftest_task")
    )
    parser.add_argument(
        "--selftest-chunks", type=int, default=command_default("serve.robotwin", "selftest_chunks")
    )
    return parser


def robotwin(argv=None):
    parser = build_robotwin_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.hosts.robotwin import run_from_options

    return run_from_options(options)


def build_robotwin_policy_parser():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=command_default("serve.robotwin_policy", "host"))
    ap.add_argument("--port", type=int, default=command_default("serve.robotwin_policy", "port"))
    ap.add_argument(
        "--train-config", default=command_default("serve.robotwin_policy", "train_config")
    )
    ap.add_argument("--model-name", default=command_default("serve.robotwin_policy", "model_name"))
    ap.add_argument(
        "--checkpoint-id", default=command_default("serve.robotwin_policy", "checkpoint_id")
    )
    ap.add_argument(
        "--pi0-step", type=int, default=command_default("serve.robotwin_policy", "pi0_step")
    )
    ap.add_argument(
        "--config-source",
        choices=["metadata", "registered"],
        default=command_default("serve.robotwin_policy", "config_source"),
    )
    ap.add_argument("--no-warmup", action="store_true")
    ap.add_argument(
        "--prompt-prefix-from-config",
        action="store_true",
        help="prepend the train config's data.default_prompt to every instruction "
        "(for checkpoints trained with a scene prefix; off by default)",
    )
    return ap


def robotwin_policy(argv=None):
    parser = build_robotwin_policy_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.launch.model_servers import run_robotwin as run_from_options

    return run_from_options(options)


def planner(argv=None):
    """Internal JSONL worker entry; simulator execution stays in the parent runtime."""
    import argparse
    import json
    import sys

    argparse.ArgumentParser(description=planner.__doc__).parse_args(argv)
    from robouse_rsi.integrations.providers.native_worker import run

    try:
        run(json.loads(sys.stdin.readline()))
    except Exception as exc:
        print(json.dumps({"kind": "error", "error": f"{type(exc).__name__}: {exc}"}), flush=True)
        raise


def adapter(argv=None):
    parser = argparse.ArgumentParser(description="Host an isolated RoboUse-RSI adapter.")
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args(argv)
    from robouse_rsi.integrations.transport.local_adapter import serve_adapter

    return serve_adapter(json.loads(args.config.read_text()))


def file_relay(argv=None):
    """Serve structured model requests from a configured shared directory."""
    from robouse_rsi.runtime.services.file_relay import run_from_options

    parser = argparse.ArgumentParser(description=file_relay.__doc__)
    parser.add_argument("--config", required=True, type=Path)
    result = run_from_options(parser.parse_args(argv))
    print(json.dumps(result, indent=2))
    return 0
