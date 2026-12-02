"""CLI command handlers for analysis; no domain implementation lives here."""

from __future__ import annotations

import argparse
from importlib import import_module
from pathlib import Path

from robouse_rsi.config.cli_defaults import command_default


def paired(argv=None):
    from robouse_rsi.config.paths import results_root
    from robouse_rsi.evaluation.comparison.paired import summarize

    parser = argparse.ArgumentParser(
        description="Summarize saved paired trials without starting services."
    )
    parser.add_argument("run", nargs="?", default=command_default("analysis.paired", "run"))
    parser.add_argument("--root", type=Path, default=results_root())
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
    from robouse_rsi.evaluation.runners.icl_replay import run_from_options

    return run_from_options(options)


def report(argv=None):
    import sys

    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == "supervision-compare":
        parser = argparse.ArgumentParser(
            description="Render saved Spotter experiment trajectories."
        )
        parser.add_argument("--manifest", type=Path, required=True)
        parser.add_argument("--output", type=Path)
        options = parser.parse_args(arguments[1:])
        from robouse_rsi.evaluation.comparison.supervision import write_dashboard

        print(write_dashboard(options.manifest, options.output))
        return 0

    from robouse_rsi.config.paths import results_root

    parser = argparse.ArgumentParser(
        description="Inspect saved results without simulator startup; --audit explicitly requests a model review."
    )
    parser.add_argument(
        "operation",
        choices=(
            "status",
            "summarize",
            "visualize",
            "supervision",
            "paired",
            "supervision-compare",
        ),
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
        from robouse_rsi.evaluation.comparison.paired import summarize

        print("\n".join(summarize(results_root(), str(args.batch or "*"))))
        return 0
    batch = args.batch or Path((results_root() / "icl-codex/latest-batch.txt").read_text().strip())
    module = import_module(
        {
            "status": "robouse_rsi.evaluation.records.status",
            "summarize": "robouse_rsi.evaluation.metrics.summarize",
            "visualize": "robouse_rsi.evaluation.visualization",
            "supervision": "robouse_rsi.evaluation.records.supervision",
        }[args.operation]
    )
    if args.audit:
        from robouse_rsi.evaluation.runners.audit import audit

        audit(batch, model=args.review_model, reviewer_config=args.reviewer_config)
    return module.run(batch)


def website(argv=None):
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    from robouse_rsi.utils.paths import bundled_root

    parser = argparse.ArgumentParser(description="Serve the bundled RoboUse-RSI project website.")
    parser.add_argument("--port", type=int, default=8092)
    args = parser.parse_args(argv)
    handler = partial(SimpleHTTPRequestHandler, directory=bundled_root() / "website/static")
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"RoboUse-RSI website: http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def ui(argv=None):
    """Observe experiments; optionally enable a configured finite job launcher."""
    from robouse_rsi.config.paths import results_root
    from robouse_rsi.ui.server import serve

    parser = argparse.ArgumentParser(
        description="Inspect experiments in the RoboUse-RSI workspace; optionally launch presets."
    )
    parser.add_argument(
        "root",
        type=Path,
        nargs="?",
        default=results_root(),
        help="Experiment directory or runs directory containing experiments",
    )
    parser.add_argument("--port", type=int, default=command_default("analysis.ui", "port"))
    parser.add_argument(
        "--allow-editor-embedding",
        action="store_true",
        help="Allow the read-only workspace in the VS Code desktop browser",
    )
    parser.add_argument(
        "--launch-manifest",
        type=Path,
        help="Allow launching bounded experiment presets from this file",
    )
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    if args.allow_editor_embedding and args.launch_manifest:
        parser.error("--allow-editor-embedding cannot be combined with --launch-manifest")
    try:
        launcher = None
        if args.launch_manifest:
            from robouse_rsi.runtime.launch.experiments import ExperimentLauncher

            launcher = ExperimentLauncher(args.launch_manifest)
        serve(
            args.root,
            args.port,
            launcher=launcher,
            allow_editor_embedding=args.allow_editor_embedding,
        )
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Could not start the RoboUse-RSI workspace: {exc}\n")
    return 0


def organize_artifacts(argv=None):
    """Offline maintenance of a finished experiment's attachments."""
    import json

    from robouse_rsi.runtime.recording.artifact_migration import organize_artifacts as organize

    parser = argparse.ArgumentParser(description="分类并格式化已结束实验的附件，保留原目录备份。")
    parser.add_argument("run", type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(organize(args.run), ensure_ascii=False, indent=2))
    return 0


def organize_records(argv=None):
    import argparse
    from pathlib import Path

    from robouse_rsi.cli.output import emit
    from robouse_rsi.runtime.recording.names_migration import organize_record_names

    parser = argparse.ArgumentParser(description="按顺序重命名已结束实验的日志和附件，并更新引用。")
    parser.add_argument("run", type=Path)
    args = parser.parse_args(argv)
    emit(organize_record_names(args.run))
    return 0
