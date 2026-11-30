"""RoboUse-RSI commands for execution, services, robot tools, memory and artifacts."""

from __future__ import annotations

import argparse
from importlib import import_module

COMMANDS = {
    "reproduce": "reproduction_commands:run",
    "launch": "run_commands:launch",
    "agent": "run_commands:agent",
    "run-path": "run_commands:directory",
    "hexashell": "hexashell_commands:run",
    "pyrualean": "pyrualean_commands:run",
    "robot-cells-worker": "robot_cells_commands:worker",
    "pyrualean-worker": "pyrualean_commands:worker",
    "explore": "run_commands:explore",
    "campaign": "run_commands:campaign",
    "health": "serve_commands:health",
    "icl-batch": "run_commands:batch",
    "supervise": "run_commands:supervise",
    "benchmark": "run_commands:benchmark",
    "icl": "run_commands:icl",
    "tools": "tools_commands:model",
    "harness": "tools_commands:harness",
    "analysis": "analysis_commands:report",
    "website": "analysis_commands:website",
    "ui": "analysis_commands:ui",
    "organize-records": "analysis_commands:organize_records",
    "organize-artifacts": "analysis_commands:organize_artifacts",
    "replay": "analysis_commands:replay",
    "smoke": "evaluate_commands:smoke",
    "quota": "serve_commands:quota",
}
GROUPS = {
    "methods": {
        "list": "method_commands:list_methods",
        "show": "method_commands:show",
        "create": "method_commands:create_method",
        "run": "method_commands:run",
    },
    "datasets": {"finalize": "dataset_commands:finalize"},
    "screen": {"window": "supervision_commands:screen", "health": "supervision_commands:health"},
    "memory": {
        "corpus": "memory_commands:corpus",
        "freeze": "memory_commands:freeze",
        "build": "memory_commands:build",
        "annotate": "memory_commands:annotate",
        "select": "memory_commands:select",
        "fewshot": "memory_commands:fewshot",
        "reference": "memory_commands:reference",
        "ledger": "memory_commands:ledger",
    },
    "assets": {
        "task-pack": "assets_commands:task_pack",
        "download": "assets_commands:download",
        "models": "assets_commands:models",
        "robodojo": "assets_commands:robodojo",
    },
    "serve": {
        "file-relay": "serve_commands:file_relay",
        "adapter": "serve_commands:adapter",
        "planner": "serve_commands:planner",
        "policy": "serve_commands:policy",
        "icl": "serve_commands:icl",
        "pi05": "serve_commands:pi05",
        "robotwin-policy": "serve_commands:robotwin_policy",
        "robocasa": "serve_commands:robocasa",
        "robotwin": "serve_commands:robotwin",
        "environment": "serve_commands:environment",
        "robodojo": "run_commands:robodojo",
    },
    "evaluate": {
        "acceleration": "acceleration_commands:evaluate",
        "motion": "motion_commands:evaluate",
        "policy": "evaluate_commands:policy",
        "robocasa": "evaluate_commands:robocasa",
        "tracked": "evaluate_commands:tracked",
        "targeted": "evaluate_commands:targeted",
        "branching": "evaluate_commands:branching",
    },
    "judge-api": {
        "codex": "supervision_commands:codex",
        "responses": "supervision_commands:responses",
        "qwen": "supervision_commands:qwen",
    },
}
LEGACY_COMMANDS = ("run", "policy", "judge", "summary")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="robouse-rsi", description=__doc__)
    parser.add_argument("command", choices=(*COMMANDS, *GROUPS, *LEGACY_COMMANDS))
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command in LEGACY_COMMANDS:
        from robouse_rsi.cli.dispatch import run

        return run(args.command, args.arguments)
    if args.command in GROUPS:
        group = argparse.ArgumentParser(prog=f"robouse-rsi {args.command}")
        group.add_argument("operation", choices=GROUPS[args.command])
        group.add_argument("arguments", nargs=argparse.REMAINDER)
        selected = group.parse_args(args.arguments)
        module, arguments = GROUPS[args.command][selected.operation], selected.arguments
    else:
        module, arguments = COMMANDS[args.command], args.arguments
    module, handler = module.split(":", 1)
    return getattr(import_module("robouse_rsi.cli." + module), handler)(arguments) or 0


if __name__ == "__main__":
    raise SystemExit(main())
