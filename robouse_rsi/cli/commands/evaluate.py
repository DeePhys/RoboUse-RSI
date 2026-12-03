from __future__ import annotations

import argparse
from pathlib import Path

from robouse_rsi.cli.arguments import add_run_output_arguments
from robouse_rsi.config.runtime.cli_defaults import command_defaults


def _add_episode_arguments(parser):
    parser.add_argument("--task", required=True, dest="task_name")
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--trials", required=True, type=int, dest="num_trials_per_task")
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--run-id")


def _add_single_query_arguments(parser, defaults):
    parser.add_argument(
        "--num-queries",
        type=int,
        default=defaults["num_queries"],
        choices=(1,),
        dest="num_queries_best_of_n",
        help="single sequential policy sample per request (must be 1)",
    )
    parser.add_argument("--query-seed-stride", type=int, default=defaults["query_seed_stride"])


def _add_rollout_arguments(
    parser, defaults, *, controller_configs_path, layout_ids, branching=False
):
    parser.add_argument("--chunk-size", type=int, default=defaults["chunk_size"])
    parser.add_argument("--num-open-loop-steps", type=int, default=defaults["num_open_loop_steps"])
    parser.add_argument(
        "--num-denoising-steps-action",
        type=int,
        default=defaults["num_denoising_steps_action"],
    )
    if not branching:
        parser.add_argument("--request-future-images", action="store_true")
    parser.add_argument(
        "--obj-instance-split",
        default=defaults["obj_instance_split"],
        choices=("A", "B") if branching else ("A",),
    )
    parser.add_argument("--layout-and-style-ids", default=layout_ids)
    parser.add_argument("--no-flip-images", action="store_false", dest="flip_images")
    parser.add_argument("--timeout-seconds", type=float, default=defaults["timeout_seconds"])
    parser.add_argument("--retries", type=int, default=defaults["retries"])
    parser.add_argument("--controller-configs-path", type=Path, default=controller_configs_path)


def build_branching_parser() -> argparse.ArgumentParser:
    from robouse_rsi.evaluation.runners.branching import DEFAULT_TEST_LAYOUTS
    from robouse_rsi.evaluation.runners.robocasa import CONTROLLER_CONFIGS_PATH

    cli_defaults = command_defaults("evaluate.branching")
    parser = argparse.ArgumentParser(description="Command-line arguments for evaluate branching.")
    _add_episode_arguments(parser)
    parser.add_argument(
        "--num-queries",
        type=int,
        default=cli_defaults["num_queries"],
        dest="num_queries_best_of_n",
    )
    _add_rollout_arguments(
        parser,
        cli_defaults,
        controller_configs_path=CONTROLLER_CONFIGS_PATH,
        layout_ids=DEFAULT_TEST_LAYOUTS,
        branching=True,
    )
    parser.add_argument("--decision-horizon", type=int, default=cli_defaults["decision_horizon"])
    parser.add_argument(
        "--branch-count",
        type=int,
        default=cli_defaults["branch_count"],
        dest="max_local_retry_queries",
        help="K: number of sibling counterfactual branches sampled per eligible anchor",
    )
    parser.add_argument(
        "--recursive-retry-from-retry-query",
        action=argparse.BooleanOptionalAction,
        default=cli_defaults["recursive_retry_from_retry_query"],
        help="must remain false because counterfactual branches are siblings",
    )
    parser.add_argument(
        "--in-dist-include-grasp-chunk",
        action=argparse.BooleanOptionalAction,
        default=cli_defaults["in_dist_include_grasp_chunk"],
        help="also anchor the grasp-achieving chunk's own t0 (pregrasp_offset=0)",
    )
    parser.add_argument(
        "--in-dist-pregrasp-chunks",
        type=int,
        default=cli_defaults["in_dist_pregrasp_chunks"],
        help="N: anchor on the last N chunks before the grasp-achieving one "
        "when an in_distribution trigger fires (1 = original behaviour)",
    )
    parser.add_argument(
        "--alternate-seed-offset",
        type=int,
        default=cli_defaults["alternate_seed_offset"],
    )
    parser.add_argument(
        "--alternate-episode-stride",
        type=int,
        default=cli_defaults["alternate_episode_stride"],
    )
    parser.add_argument(
        "--anchor-kind",
        choices=("post_failure", "in_distribution", "both"),
        default=cli_defaults["anchor_kind"],
        help="pre_action was dropped 2026-09-03 -- see module docstring; "
        "in_distribution added 2026-09-03 for T17",
    )
    return parser


def branching(argv=None):
    parser = build_branching_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.evaluation.runners.branching import run_from_options

    return run_from_options(options)


def build_policy_parser():
    parser = argparse.ArgumentParser(description="Command-line arguments for evaluate.")
    parser.add_argument("--benchmark", choices=("robocasa", "robotwin"))
    parser.add_argument("--config", type=Path, required=True)
    add_run_output_arguments(parser)
    return parser


def policy(argv=None):
    parser = build_policy_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.evaluation.runners.policy import run_from_options

    return run_from_options(options)


def build_robocasa_parser() -> argparse.ArgumentParser:
    from robouse_rsi.evaluation.runners.robocasa import CONTROLLER_CONFIGS_PATH

    cli_defaults = command_defaults("evaluate.robocasa")
    parser = argparse.ArgumentParser(description="Command-line arguments for evaluate robocasa.")
    _add_episode_arguments(parser)
    _add_single_query_arguments(parser, cli_defaults)
    _add_rollout_arguments(
        parser,
        cli_defaults,
        controller_configs_path=CONTROLLER_CONFIGS_PATH,
        layout_ids=cli_defaults["layout_and_style_ids"],
    )
    return parser


def robocasa(argv=None):
    parser = build_robocasa_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.evaluation.runners.robocasa import run_from_options

    return run_from_options(options)


def build_smoke_parser():
    cli_defaults = command_defaults("evaluate.smoke")
    parser = argparse.ArgumentParser(description="Command-line arguments for smoke.")
    parser.add_argument("--benchmark", choices=("robotwin", "robocasa"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task")
    parser.add_argument("--steps", type=int, default=cli_defaults["steps"])
    parser.add_argument("--seed", type=int, default=cli_defaults["seed"])
    return parser


def smoke(argv=None):
    parser = build_smoke_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.validation.benchmark import run_from_options

    return run_from_options(options)


def build_targeted_parser() -> argparse.ArgumentParser:
    from robouse_rsi.evaluation.runners.targeted import CONTROLLER_CONFIGS_PATH

    cli_defaults = command_defaults("evaluate.targeted")
    parser = argparse.ArgumentParser(description="Command-line arguments for evaluate targeted.")
    _add_episode_arguments(parser)
    _add_single_query_arguments(parser, cli_defaults)
    parser.add_argument("--targeted-branches", type=int, default=cli_defaults["targeted_branches"])
    parser.add_argument(
        "--max-positive-branches-per-anchor",
        type=int,
        default=cli_defaults["max_positive_branches_per_anchor"],
    )
    parser.add_argument(
        "--branch-seed-offset",
        type=int,
        default=cli_defaults["branch_seed_offset"],
    )
    parser.add_argument(
        "--branch-episode-stride",
        type=int,
        default=cli_defaults["branch_episode_stride"],
    )
    parser.add_argument(
        "--branch-query-stride",
        type=int,
        default=cli_defaults["branch_query_stride"],
    )
    parser.add_argument(
        "--failed-grasp-distance-threshold",
        type=float,
        default=cli_defaults["failed_grasp_distance_threshold"],
    )
    parser.add_argument(
        "--failed-grasp-aperture-delta-threshold",
        type=float,
        default=cli_defaults["failed_grasp_aperture_delta_threshold"],
    )
    _add_rollout_arguments(
        parser,
        cli_defaults,
        controller_configs_path=CONTROLLER_CONFIGS_PATH,
        layout_ids=cli_defaults["layout_and_style_ids"],
    )
    return parser


def targeted(argv=None):
    parser = build_targeted_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.evaluation.runners.targeted import run_from_options

    return run_from_options(options)


def build_tracked_parser() -> argparse.ArgumentParser:
    from robouse_rsi.evaluation.runners.robocasa_tracked import CONTROLLER_CONFIGS_PATH

    cli_defaults = command_defaults("evaluate.tracked")
    parser = argparse.ArgumentParser(description="Command-line arguments for evaluate tracked.")
    _add_episode_arguments(parser)
    _add_single_query_arguments(parser, cli_defaults)
    _add_rollout_arguments(
        parser,
        cli_defaults,
        controller_configs_path=CONTROLLER_CONFIGS_PATH,
        layout_ids=cli_defaults["layout_and_style_ids"],
    )
    return parser


def tracked(argv=None):
    parser = build_tracked_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.evaluation.runners.robocasa_tracked import run_from_options

    return run_from_options(options)
