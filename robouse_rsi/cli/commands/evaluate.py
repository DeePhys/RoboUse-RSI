"""CLI command handlers for evaluate; no domain implementation lives here."""

from __future__ import annotations

import argparse
from pathlib import Path

from robouse_rsi.config.cli_defaults import command_default


def build_branching_parser() -> argparse.ArgumentParser:
    from robouse_rsi.evaluation.runners.branching import DEFAULT_TEST_LAYOUTS
    from robouse_rsi.evaluation.runners.robocasa import CONTROLLER_CONFIGS_PATH

    parser = argparse.ArgumentParser(description="Command-line arguments for evaluate branching.")
    parser.add_argument("--task", required=True, dest="task_name")
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--trials", required=True, type=int, dest="num_trials_per_task")
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--run-id")
    parser.add_argument(
        "--num-queries",
        type=int,
        default=command_default("evaluate.branching", "num_queries"),
        dest="num_queries_best_of_n",
    )
    parser.add_argument(
        "--chunk-size", type=int, default=command_default("evaluate.branching", "chunk_size")
    )
    parser.add_argument(
        "--num-open-loop-steps",
        type=int,
        default=command_default("evaluate.branching", "num_open_loop_steps"),
    )
    parser.add_argument(
        "--num-denoising-steps-action",
        type=int,
        default=command_default("evaluate.branching", "num_denoising_steps_action"),
    )
    parser.add_argument(
        "--obj-instance-split",
        default=command_default("evaluate.branching", "obj_instance_split"),
        choices=("A", "B"),
    )
    parser.add_argument("--layout-and-style-ids", default=DEFAULT_TEST_LAYOUTS)
    parser.add_argument("--no-flip-images", action="store_false", dest="flip_images")
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=command_default("evaluate.branching", "timeout_seconds"),
    )
    parser.add_argument(
        "--retries", type=int, default=command_default("evaluate.branching", "retries")
    )
    parser.add_argument("--controller-configs-path", type=Path, default=CONTROLLER_CONFIGS_PATH)
    parser.add_argument(
        "--decision-horizon",
        type=int,
        default=command_default("evaluate.branching", "decision_horizon"),
    )
    parser.add_argument(
        "--branch-count",
        type=int,
        default=command_default("evaluate.branching", "branch_count"),
        dest="max_local_retry_queries",
        help="K: number of sibling counterfactual branches sampled per eligible anchor",
    )
    parser.add_argument(
        "--recursive-retry-from-retry-query",
        action=argparse.BooleanOptionalAction,
        default=command_default("evaluate.branching", "recursive_retry_from_retry_query"),
        help="must remain false because counterfactual branches are siblings",
    )
    parser.add_argument(
        "--in-dist-include-grasp-chunk",
        action=argparse.BooleanOptionalAction,
        default=command_default("evaluate.branching", "in_dist_include_grasp_chunk"),
        help="also anchor the grasp-achieving chunk's own t0 (pregrasp_offset=0)",
    )
    parser.add_argument(
        "--in-dist-pregrasp-chunks",
        type=int,
        default=command_default("evaluate.branching", "in_dist_pregrasp_chunks"),
        help="N: anchor on the last N chunks before the grasp-achieving one "
        "when an in_distribution trigger fires (1 = original behaviour)",
    )
    parser.add_argument(
        "--alternate-seed-offset",
        type=int,
        default=command_default("evaluate.branching", "alternate_seed_offset"),
    )
    parser.add_argument(
        "--alternate-episode-stride",
        type=int,
        default=command_default("evaluate.branching", "alternate_episode_stride"),
    )
    parser.add_argument(
        "--anchor-kind",
        choices=("post_failure", "in_distribution", "both"),
        default=command_default("evaluate.branching", "anchor_kind"),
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
    parser.add_argument("--output", type=Path)
    parser.add_argument("--results-root", type=Path)
    parser.add_argument("--experiment-name")
    return parser


def policy(argv=None):
    parser = build_policy_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.evaluation.runners.policy import run_from_options

    return run_from_options(options)


def build_robocasa_parser() -> argparse.ArgumentParser:
    from robouse_rsi.evaluation.runners.robocasa import CONTROLLER_CONFIGS_PATH

    parser = argparse.ArgumentParser(description="Command-line arguments for evaluate robocasa.")
    parser.add_argument("--task", required=True, dest="task_name")
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--trials", required=True, type=int, dest="num_trials_per_task")
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--run-id")
    parser.add_argument(
        "--num-queries",
        type=int,
        default=command_default("evaluate.robocasa", "num_queries"),
        choices=(1,),
        dest="num_queries_best_of_n",
        help="single sequential policy sample per request (must be 1)",
    )
    parser.add_argument(
        "--query-seed-stride",
        type=int,
        default=command_default("evaluate.robocasa", "query_seed_stride"),
    )
    parser.add_argument(
        "--chunk-size", type=int, default=command_default("evaluate.robocasa", "chunk_size")
    )
    parser.add_argument(
        "--num-open-loop-steps",
        type=int,
        default=command_default("evaluate.robocasa", "num_open_loop_steps"),
    )
    parser.add_argument(
        "--num-denoising-steps-action",
        type=int,
        default=command_default("evaluate.robocasa", "num_denoising_steps_action"),
    )
    parser.add_argument("--request-future-images", action="store_true")
    parser.add_argument(
        "--obj-instance-split",
        default=command_default("evaluate.robocasa", "obj_instance_split"),
        choices=("A",),
    )
    parser.add_argument(
        "--layout-and-style-ids",
        default=command_default("evaluate.robocasa", "layout_and_style_ids"),
    )
    parser.add_argument("--no-flip-images", action="store_false", dest="flip_images")
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=command_default("evaluate.robocasa", "timeout_seconds"),
    )
    parser.add_argument(
        "--retries", type=int, default=command_default("evaluate.robocasa", "retries")
    )
    parser.add_argument("--controller-configs-path", type=Path, default=CONTROLLER_CONFIGS_PATH)
    return parser


def robocasa(argv=None):
    parser = build_robocasa_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.evaluation.runners.robocasa import run_from_options

    return run_from_options(options)


def build_smoke_parser():
    parser = argparse.ArgumentParser(description="Command-line arguments for smoke.")
    parser.add_argument("--benchmark", choices=("robotwin", "robocasa"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task")
    parser.add_argument("--steps", type=int, default=command_default("evaluate.smoke", "steps"))
    parser.add_argument("--seed", type=int, default=command_default("evaluate.smoke", "seed"))
    return parser


def smoke(argv=None):
    parser = build_smoke_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.validation.benchmark import run_from_options

    return run_from_options(options)


def build_targeted_parser() -> argparse.ArgumentParser:
    from robouse_rsi.evaluation.runners.targeted import CONTROLLER_CONFIGS_PATH

    parser = argparse.ArgumentParser(description="Command-line arguments for evaluate targeted.")
    parser.add_argument("--task", required=True, dest="task_name")
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--trials", required=True, type=int, dest="num_trials_per_task")
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--run-id")
    parser.add_argument(
        "--num-queries",
        type=int,
        default=command_default("evaluate.targeted", "num_queries"),
        choices=(1,),
        dest="num_queries_best_of_n",
        help="single sequential policy sample per request (must be 1)",
    )
    parser.add_argument(
        "--query-seed-stride",
        type=int,
        default=command_default("evaluate.targeted", "query_seed_stride"),
    )
    parser.add_argument(
        "--targeted-branches",
        type=int,
        default=command_default("evaluate.targeted", "targeted_branches"),
    )
    parser.add_argument(
        "--max-positive-branches-per-anchor",
        type=int,
        default=command_default("evaluate.targeted", "max_positive_branches_per_anchor"),
    )
    parser.add_argument(
        "--branch-seed-offset",
        type=int,
        default=command_default("evaluate.targeted", "branch_seed_offset"),
    )
    parser.add_argument(
        "--branch-episode-stride",
        type=int,
        default=command_default("evaluate.targeted", "branch_episode_stride"),
    )
    parser.add_argument(
        "--branch-query-stride",
        type=int,
        default=command_default("evaluate.targeted", "branch_query_stride"),
    )
    parser.add_argument(
        "--failed-grasp-distance-threshold",
        type=float,
        default=command_default("evaluate.targeted", "failed_grasp_distance_threshold"),
    )
    parser.add_argument(
        "--failed-grasp-aperture-delta-threshold",
        type=float,
        default=command_default("evaluate.targeted", "failed_grasp_aperture_delta_threshold"),
    )
    parser.add_argument(
        "--chunk-size", type=int, default=command_default("evaluate.targeted", "chunk_size")
    )
    parser.add_argument(
        "--num-open-loop-steps",
        type=int,
        default=command_default("evaluate.targeted", "num_open_loop_steps"),
    )
    parser.add_argument(
        "--num-denoising-steps-action",
        type=int,
        default=command_default("evaluate.targeted", "num_denoising_steps_action"),
    )
    parser.add_argument("--request-future-images", action="store_true")
    parser.add_argument(
        "--obj-instance-split",
        default=command_default("evaluate.targeted", "obj_instance_split"),
        choices=("A",),
    )
    parser.add_argument(
        "--layout-and-style-ids",
        default=command_default("evaluate.targeted", "layout_and_style_ids"),
    )
    parser.add_argument("--no-flip-images", action="store_false", dest="flip_images")
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=command_default("evaluate.targeted", "timeout_seconds"),
    )
    parser.add_argument(
        "--retries", type=int, default=command_default("evaluate.targeted", "retries")
    )
    parser.add_argument("--controller-configs-path", type=Path, default=CONTROLLER_CONFIGS_PATH)
    return parser


def targeted(argv=None):
    parser = build_targeted_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.evaluation.runners.targeted import run_from_options

    return run_from_options(options)


def build_tracked_parser() -> argparse.ArgumentParser:
    from robouse_rsi.evaluation.runners.robocasa_tracked import CONTROLLER_CONFIGS_PATH

    parser = argparse.ArgumentParser(description="Command-line arguments for evaluate tracked.")
    parser.add_argument("--task", required=True, dest="task_name")
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--trials", required=True, type=int, dest="num_trials_per_task")
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--run-id")
    parser.add_argument(
        "--num-queries",
        type=int,
        default=command_default("evaluate.tracked", "num_queries"),
        choices=(1,),
        dest="num_queries_best_of_n",
        help="single sequential policy sample per request (must be 1)",
    )
    parser.add_argument(
        "--query-seed-stride",
        type=int,
        default=command_default("evaluate.tracked", "query_seed_stride"),
    )
    parser.add_argument(
        "--chunk-size", type=int, default=command_default("evaluate.tracked", "chunk_size")
    )
    parser.add_argument(
        "--num-open-loop-steps",
        type=int,
        default=command_default("evaluate.tracked", "num_open_loop_steps"),
    )
    parser.add_argument(
        "--num-denoising-steps-action",
        type=int,
        default=command_default("evaluate.tracked", "num_denoising_steps_action"),
    )
    parser.add_argument("--request-future-images", action="store_true")
    parser.add_argument(
        "--obj-instance-split",
        default=command_default("evaluate.tracked", "obj_instance_split"),
        choices=("A",),
    )
    parser.add_argument(
        "--layout-and-style-ids",
        default=command_default("evaluate.tracked", "layout_and_style_ids"),
    )
    parser.add_argument("--no-flip-images", action="store_false", dest="flip_images")
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=command_default("evaluate.tracked", "timeout_seconds"),
    )
    parser.add_argument(
        "--retries", type=int, default=command_default("evaluate.tracked", "retries")
    )
    parser.add_argument("--controller-configs-path", type=Path, default=CONTROLLER_CONFIGS_PATH)
    return parser


def tracked(argv=None):
    parser = build_tracked_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.evaluation.runners.robocasa_tracked import run_from_options

    return run_from_options(options)
