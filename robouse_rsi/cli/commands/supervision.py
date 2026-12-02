"""CLI command handlers for supervision; no domain implementation lives here."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from robouse_rsi.config.cli_defaults import command_default


def health(argv=None):
    parser = argparse.ArgumentParser(
        description="Check screener service health and optionally score one image/telemetry pair."
    )
    parser.add_argument("--image", type=Path)
    parser.add_argument("--telemetry", type=Path)
    parser.add_argument("--task", default=command_default("supervision.health", "task"))
    args = parser.parse_args(argv)
    if bool(args.image) != bool(args.telemetry):
        parser.error("--image and --telemetry must be supplied together")
    from robouse_rsi.config.detection import ScreeningSettings
    from robouse_rsi.evaluation.detection.screener import screen
    from robouse_rsi.integrations.transport.health import chat_replicas
    from robouse_rsi.runtime.services.chat_client import ReplicatedChatClient

    settings = ScreeningSettings.from_environment(os.environ)

    print(json.dumps(chat_replicas(settings), ensure_ascii=False))
    if args.image:
        print(
            json.dumps(
                screen(
                    args.image.read_bytes(),
                    args.telemetry.read_text(),
                    args.task,
                    service=ReplicatedChatClient(settings),
                    settings=settings,
                ),
                ensure_ascii=False,
            )
        )
    return 0


def build_qwen_parser():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--image")
    ap.add_argument("--resume")
    ap.add_argument("--model", default=command_default("supervision.qwen", "model"))
    ap.add_argument(
        "--effort", default=command_default("supervision.qwen", "effort")
    )  # compatibility flag; ignored by the local model
    ap.add_argument("--timeout", type=int, default=command_default("supervision.qwen", "timeout"))
    ap.add_argument("--retries", type=int, default=command_default("supervision.qwen", "retries"))
    ap.add_argument(
        "--think",
        choices=["0", "1"],
        default=command_default("supervision.qwen", "think"),
        help="1: Qwen3 thinks before it answers (the driver asks this for the repair turns only)",
    )
    return ap


def qwen(argv=None):
    parser = build_qwen_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.integrations.providers.qwen_judge import run_from_options

    return run_from_options(options)


def build_responses_parser():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--image")
    ap.add_argument("--resume")
    ap.add_argument("--model", default=command_default("supervision.responses", "model"))
    ap.add_argument("--effort", default=command_default("supervision.responses", "effort"))
    ap.add_argument(
        "--timeout", type=int, default=command_default("supervision.responses", "timeout")
    )
    ap.add_argument(
        "--retries", type=int, default=command_default("supervision.responses", "retries")
    )
    return ap


def responses(argv=None):
    parser = build_responses_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.integrations.providers.responses_judge import run_from_options

    return run_from_options(options)


def codex(argv=None):
    parser = argparse.ArgumentParser(description="Persistent, tool-free Codex supervision judge")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--image")
    parser.add_argument("--resume")
    parser.add_argument("--binary", default="codex")
    parser.add_argument("--model", default=command_default("supervision.responses", "model"))
    parser.add_argument(
        "--effort",
        choices=("low", "medium", "high", "xhigh"),
        default=command_default("supervision.responses", "effort"),
    )
    parser.add_argument(
        "--timeout", type=float, default=command_default("supervision.responses", "timeout")
    )
    options = parser.parse_args(argv)
    from robouse_rsi.integrations.providers.codex_judge import run_from_options

    return run_from_options(options)


def build_screen_parser():
    ap = argparse.ArgumentParser(description="Command-line arguments for screen.".split("\n")[0])
    ap.add_argument("--montage", required=True, help="overview image for this window (PNG/JPEG)")
    ap.add_argument("--telemetry", required=True, help="telemetry table text file for this window")
    ap.add_argument("--task", required=True)
    ap.add_argument(
        "--engine",
        choices=("qwen", "codex"),
        default=os.environ.get("SCREENER_ENGINE", "qwen"),
        help="screening transport; codex uses the locally signed-in model",
    )
    ap.add_argument("--model", default=os.environ.get("SCREENER_MODEL"))
    ap.add_argument(
        "--effort",
        choices=("low", "medium", "high", "xhigh"),
        default=os.environ.get("SCREENER_EFFORT", "medium"),
    )
    ap.add_argument(
        "--prev-flags",
        default=command_default("supervision.screen", "prev_flags"),
        help="comma-separated true/false: the flags of the earlier windows in this episode",
    )
    ap.add_argument(
        "--host",
        default=os.environ.get("SCREENER_HOST", "127.0.0.1"),
        help="host running vLLM. On another machine give its IP (the driver passes $SCREENER_HOST)",
    )
    ap.add_argument("--out", default=None, help="write the full result here (screen_w{N}.json)")
    ap.add_argument(
        "--tag",
        default=command_default("supervision.screen", "tag"),
        help="window tag in the lease filename, to tell who is holding it",
    )
    ap.add_argument(
        "--family",
        default=command_default("supervision.screen", "family"),
        help="cosmos | pi05 | robotwin: RoboTwin's telemetry table has no width(mm) column, so its empty-grasp rule is computed here",
    )
    return ap


def screen(argv=None):
    parser = build_screen_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.evaluation.runners.screening import run_from_options

    return run_from_options(options)
