"""RoboUse-RSI commands for execution, services, robot tools, memory and artifacts."""

from __future__ import annotations

import argparse
from importlib import import_module

COMMANDS = {
    "launch": "run:launch",
    "agent": "run:agent",
    "run-path": "run:directory",
    "hexashell": "hexashell:run",
    "hexashell-standard": "hexashell_standard:run",
    "libero-baseline": "libero_baseline:run",
    "libero-baseline-smoke-worker": "libero_smoke:run",
    "pyrualean": "pyrualean:run",
    "robot-cells-worker": "robot_cells:worker",
    "pyrualean-worker": "pyrualean:worker",
    "explore": "run:explore",
    "campaign": "run:campaign",
    "health": "serve:health",
    "icl-batch": "run:batch",
    "supervise": "run:supervise",
    "benchmark": "run:benchmark",
    "icl": "run:icl",
    "tools": "tools:model",
    "harness": "tools:harness",
    "analysis": "analysis:report",
    "summary": "analysis:paired",
    "ui": "analysis:ui",
    "organize-records": "analysis:organize_records",
    "organize-artifacts": "analysis:organize_artifacts",
    "replay": "analysis:replay",
    "smoke": "evaluate:smoke",
    "quota": "serve:quota",
}
GROUPS = {
    "methods": {
        "list": "methods:list_methods",
        "show": "methods:show",
        "create": "methods:create_method",
        "run": "methods:run",
    },
    "datasets": {"finalize": "datasets:finalize"},
    "screen": {"window": "supervision:screen", "health": "supervision:health"},
    "memory": {
        "corpus": "memory:corpus",
        "freeze": "memory:freeze",
        "build": "memory:build",
        "annotate": "memory:annotate",
        "select": "memory:select",
        "fewshot": "memory:fewshot",
        "reference": "memory:reference",
        "ledger": "memory:ledger",
    },
    "assets": {
        "task-pack": "assets:task_pack",
        "download": "assets:download",
        "models": "assets:models",
        "robodojo": "assets:robodojo",
    },
    "serve": {
        "file-relay": "serve:file_relay",
        "adapter": "serve:adapter",
        "planner": "serve:planner",
        "policy": "serve:policy",
        "icl": "serve:icl",
        "pi05": "serve:pi05",
        "robotwin-policy": "serve:robotwin_policy",
        "robocasa": "serve:robocasa",
        "robotwin": "serve:robotwin",
        "environment": "serve:environment",
        "robodojo": "run:robodojo",
    },
    "evaluate": {
        "acceleration": "acceleration:evaluate",
        "motion": "motion:evaluate",
        "policy": "evaluate:policy",
        "robocasa": "evaluate:robocasa",
        "tracked": "evaluate:tracked",
        "targeted": "evaluate:targeted",
        "branching": "evaluate:branching",
    },
    "judge-api": {
        "codex": "supervision:codex",
        "responses": "supervision:responses",
        "qwen": "supervision:qwen",
    },
}
SUPERVISION_COMMANDS = ("run", "policy", "judge")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m robouse_rsi", description=__doc__)
    parser.add_argument("command", choices=(*COMMANDS, *GROUPS, *SUPERVISION_COMMANDS))
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command in SUPERVISION_COMMANDS:
        from robouse_rsi.cli.dispatch import run

        return run(args.command, args.arguments)
    if args.command in GROUPS:
        group = argparse.ArgumentParser(prog=f"python -m robouse_rsi {args.command}")
        group.add_argument("operation", choices=GROUPS[args.command])
        group.add_argument("arguments", nargs=argparse.REMAINDER)
        selected = group.parse_args(args.arguments)
        command_target = GROUPS[args.command][selected.operation]
        arguments = selected.arguments
    else:
        command_target = COMMANDS[args.command]
        arguments = args.arguments
    module_name, handler_name = command_target.split(":", 1)
    command_module = import_module("robouse_rsi.cli.commands." + module_name)
    handler = getattr(command_module, handler_name)
    return handler(arguments) or 0


if __name__ == "__main__":
    raise SystemExit(main())
