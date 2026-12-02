from argparse import ArgumentParser
from pathlib import Path

from robouse_rsi.config.paths import data_root
from robouse_rsi.utils.paths import PROJECT_ROOT


def add_run_output_arguments(parser: ArgumentParser, *, output_help: str | None = None) -> None:
    parser.add_argument("--output", type=Path, help=output_help)
    parser.add_argument("--results-root", type=Path)
    parser.add_argument("--experiment-name")


def add_robodojo_episode_arguments(parser: ArgumentParser, *, max_steps_help: str) -> None:
    parser.add_argument("--task", default="fold_clothes")
    parser.add_argument("--variant", choices=("standard", "random"), default="standard")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--layout", type=int, default=0)
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument("--data-root", type=Path, default=data_root())
    parser.add_argument(
        "--sim-python", type=Path, default=PROJECT_ROOT / ".venvs/robodojo-cloth/bin/python"
    )
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--max-steps", type=int, help=max_steps_help)


def add_policy_worker_arguments(parser: ArgumentParser) -> None:
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--fd", type=int)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--capture-only", action="store_true")
