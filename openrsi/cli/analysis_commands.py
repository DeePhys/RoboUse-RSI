"""CLI command handlers for analysis; no domain implementation lives here."""

from __future__ import annotations

import argparse
from importlib import import_module
from pathlib import Path

from openrsi.config.cli_defaults import command_default


def paired(argv=None):
    from openrsi.analysis.paired import summarize
    from openrsi.utils.paths import PROJECT_ROOT

    parser = argparse.ArgumentParser(
        description="Summarize saved paired trials without starting services."
    )
    parser.add_argument("run", nargs="?", default=command_default("analysis.paired", "run"))
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT / "runs")
    args = parser.parse_args(argv)
    print("\n".join(summarize(args.root, args.run)))
    return 0


def build_replay_parser():
    parser = argparse.ArgumentParser(description="Command-line arguments for replay.")
    parser.add_argument("run")
    parser.add_argument("--output", required=True)
    return parser


def replay(argv=None):
    parser = build_replay_parser()
    options = parser.parse_args(argv)
    from openrsi.runtime.replay_icl import run_from_options

    return run_from_options(options)


def report(argv=None):
    import sys

    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == "roboprobe":
        from openrsi.cli.roboprobe_analysis import report as roboprobe_report

        return roboprobe_report(arguments[1:])
    if arguments and arguments[0] == "supervision-compare":
        parser = argparse.ArgumentParser(description="Render saved Spotter experiment trajectories.")
        parser.add_argument("--manifest", type=Path, required=True)
        parser.add_argument("--output", type=Path)
        options = parser.parse_args(arguments[1:])
        from openrsi.analysis.supervision_compare import write_dashboard

        print(write_dashboard(options.manifest, options.output))
        return 0

    from openrsi.utils.paths import PROJECT_ROOT

    parser = argparse.ArgumentParser(
        description="Inspect saved results without simulator startup; --audit explicitly requests a model review."
    )
    parser.add_argument(
        "operation", choices=("status", "summarize", "visualize", "supervision", "paired", "roboprobe", "supervision-compare")
    )
    parser.add_argument("batch", type=Path, nargs="?")
    parser.add_argument(
        "--audit", action="store_true", help="Run a post-hoc expert on saved supervision evidence"
    )
    parser.add_argument(
        "--review-model", default=command_default("analysis.report", "review_model")
    )
    parser.add_argument(
        "--reviewer-config",
        type=Path,
        help="Service configuration with a judge binding for --audit",
    )
    args = parser.parse_args(argv)
    if args.audit and args.operation != "supervision":
        parser.error("--audit is only supported for supervision")
    if args.reviewer_config and not args.audit:
        parser.error("--reviewer-config requires --audit")
    if args.operation == "paired":
        from openrsi.analysis.paired import summarize

        print("\n".join(summarize(PROJECT_ROOT / "runs", str(args.batch or "*"))))
        return 0
    batch = args.batch or Path(
        (PROJECT_ROOT / "runs/icl-codex/latest-batch.txt").read_text().strip()
    )
    module = import_module("openrsi.analysis." + args.operation)
    if args.audit:
        from openrsi.runtime.evaluation.audit import audit

        audit(batch, model=args.review_model, reviewer_config=args.reviewer_config)
    return module.run(batch)
