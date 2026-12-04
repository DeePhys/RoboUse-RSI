from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from robouse_rsi.config.runtime.cli_defaults import command_default, command_defaults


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
    from robouse_rsi.config.evaluation.detection import ScreeningSettings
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


def _add_judge_input_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--image")
    parser.add_argument("--resume")


def build_qwen_parser():
    cli_defaults = command_defaults("supervision.qwen")
    parser = argparse.ArgumentParser()
    _add_judge_input_arguments(parser)
    parser.add_argument("--model", default=cli_defaults["model"])
    parser.add_argument(
        "--effort", default=cli_defaults["effort"]
    )  # compatibility flag; ignored by the local model
    parser.add_argument("--timeout", type=int, default=cli_defaults["timeout"])
    parser.add_argument("--retries", type=int, default=cli_defaults["retries"])
    parser.add_argument(
        "--think",
        choices=["0", "1"],
        default=cli_defaults["think"],
        help="1: Qwen3 thinks before it answers (the driver asks this for the repair turns only)",
    )
    return parser


def qwen(argv=None):
    parser = build_qwen_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.integrations.providers.qwen_judge import run_from_options

    return run_from_options(options)


def build_responses_parser():
    cli_defaults = command_defaults("supervision.responses")
    parser = argparse.ArgumentParser()
    _add_judge_input_arguments(parser)
    parser.add_argument("--model", default=cli_defaults["model"])
    parser.add_argument("--effort", default=cli_defaults["effort"])
    parser.add_argument("--timeout", type=int, default=cli_defaults["timeout"])
    parser.add_argument("--retries", type=int, default=cli_defaults["retries"])
    return parser


def responses(argv=None):
    parser = build_responses_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.integrations.providers.responses_judge import run_from_options

    return run_from_options(options)


def codex(argv=None):
    cli_defaults = command_defaults("supervision.responses")
    parser = argparse.ArgumentParser(description="Persistent, tool-free Codex supervision judge")
    _add_judge_input_arguments(parser)
    parser.add_argument("--binary", default="codex")
    parser.add_argument("--model", default=cli_defaults["model"])
    parser.add_argument(
        "--effort",
        choices=("low", "medium", "high", "xhigh"),
        default=cli_defaults["effort"],
    )
    parser.add_argument("--timeout", type=float, default=cli_defaults["timeout"])
    options = parser.parse_args(argv)
    from robouse_rsi.integrations.providers.codex_judge import run_from_options

    return run_from_options(options)


def build_screen_parser():
    cli_defaults = command_defaults("supervision.screen")
    parser = argparse.ArgumentParser(description="Command-line arguments for screen.")
    parser.add_argument(
        "--montage", required=True, help="overview image for this window (PNG/JPEG)"
    )
    parser.add_argument(
        "--telemetry", required=True, help="telemetry table text file for this window"
    )
    parser.add_argument("--task", required=True)
    parser.add_argument(
        "--engine",
        choices=("qwen", "codex"),
        default=os.environ.get("SCREENER_ENGINE", "qwen"),
        help="screening transport; codex uses the locally signed-in model",
    )
    parser.add_argument("--model", default=os.environ.get("SCREENER_MODEL"))
    parser.add_argument(
        "--effort",
        choices=("low", "medium", "high", "xhigh"),
        default=os.environ.get("SCREENER_EFFORT", "medium"),
    )
    parser.add_argument(
        "--prev-flags",
        default=cli_defaults["prev_flags"],
        help="comma-separated true/false: the flags of the earlier windows in this episode",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("SCREENER_HOST", "127.0.0.1"),
        help="host running vLLM. On another machine give its IP (the driver passes $SCREENER_HOST)",
    )
    parser.add_argument("--out", default=None, help="write the full result here (screen_w{N}.json)")
    parser.add_argument(
        "--tag",
        default=cli_defaults["tag"],
        help="window tag in the lease filename, to tell who is holding it",
    )
    parser.add_argument(
        "--family",
        default=cli_defaults["family"],
        help="cosmos | pi05 | robotwin: RoboTwin's telemetry table has no width(mm) column, so its empty-grasp rule is computed here",
    )
    return parser


def screen(argv=None):
    parser = build_screen_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.evaluation.runners.screening import run_from_options

    return run_from_options(options)
