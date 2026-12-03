from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from pathlib import Path

from robouse_rsi.config.runtime.cli_defaults import command_default, command_defaults


def build_annotate_parser():
    cli_defaults = command_defaults("memory.annotate")
    parser = argparse.ArgumentParser()
    parser.add_argument("--family", default=cli_defaults["family"])
    parser.add_argument("--redo", action="store_true")
    parser.add_argument("--model", default=cli_defaults["model"])
    parser.add_argument(
        "--engine",
        choices=["api", "qwen"],
        default=cli_defaults["engine"],
        help="qwen: annotate with the local Qwen on the H20 (free, same model that judges)",
    )
    return parser


def annotate(argv=None):
    parser = build_annotate_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.datasets.annotation import run_from_options

    results = run_from_options(options)
    for result in results:
        print(
            f"{result['status']}: {result['path']}"
            + (f" — {result['error']}" if result.get("error") else "")
        )
    return int(any(result["status"] == "error" for result in results))


def build_build_parser():
    from robouse_rsi.utils.paths import external_assets

    cli_defaults = command_defaults("memory.build")
    parser = argparse.ArgumentParser()
    parser.add_argument("--family", required=True)
    parser.add_argument("--seed", type=int, default=cli_defaults["seed"])
    parser.add_argument("--top", type=int, default=cli_defaults["top"])
    parser.add_argument("--top-pass", type=int, default=cli_defaults["top_pass"])
    parser.add_argument("--out", default=str(external_assets() / "data/fewshot_bank"))
    return parser


def build(argv=None):
    parser = build_build_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.datasets.fewshot import run_from_options

    return run_from_options(options)


def build_fewshot_parser():
    cli_defaults = command_defaults("memory.fewshot")
    parser = argparse.ArgumentParser()
    parser.add_argument("--family", default=cli_defaults["family"])
    parser.add_argument("--task", default=cli_defaults["task"])
    parser.add_argument("--n", type=int, default=cli_defaults["n"])
    parser.add_argument(
        "--check", action="store_true", help="verify every task gets n=1,2,3 exemplars"
    )
    parser.add_argument(
        "--strict", action="store_true", help="require exactly n approved examples and all images"
    )
    parser.add_argument(
        "--max-images",
        type=int,
        default=cli_defaults["max_images"],
        help="cap on pictures in the whole block (0 = no cap); context frames go first, then checkpoints",
    )
    parser.add_argument(
        "--images-as",
        choices=["markers", "paths"],
        default=cli_defaults["images_as"],
    )
    return parser


def fewshot(argv=None):
    parser = build_fewshot_parser()
    options = parser.parse_args(argv)

    from robouse_rsi.config.context.memory import defaults, fewshot_root
    from robouse_rsi.context.assembly.examples import examples_text
    from robouse_rsi.context.memory.ingestion.examples import load_examples
    from robouse_rsi.methods.spotter.examples import load_supervision_examples, pick

    fewshot_dir = fewshot_root(os.environ)
    examples = load_examples(fewshot_dir)
    if options.check:
        tasks = sorted(
            {
                example_dir.rstrip("/").split("/")[-2]
                for example_dir in glob.glob(f"{fewshot_dir}/*/*/*/")
            }
            | set(defaults()["coverage_tasks"])
        )
        shortfalls = 0
        for family in ("cosmos", "pi05"):
            for task in tasks:
                for count in (1, 2, 3):
                    if options.strict:
                        try:
                            selected_examples = load_supervision_examples(
                                fewshot_dir, family=family, task=task, count=count
                            )
                        except (OSError, ValueError):
                            selected_examples = ()
                    else:
                        selected_examples = pick(family, task, count, examples=examples)
                    if len(selected_examples) < count:
                        shortfalls += 1
                    if count == 2:
                        descriptions = []
                        for entry in selected_examples:
                            example_task = entry.scope.key
                            example_family = entry.content.data["family"]
                            kind = entry.content.data["kind"]
                            scope = "same" if example_task == task else example_task
                            suffix = "" if example_family == family else f"({example_family})"
                            descriptions.append(f"{kind}:{scope}{suffix}")
                        print(f"{family:6s} {task:24s} n=2 -> " + ", ".join(descriptions))
        print("SHORTFALLS:", shortfalls)
        return 1 if shortfalls else 0
    if options.strict and options.n < 0:
        parser.error("--n must be nonnegative")
    if options.n <= 0:
        return 0
    if options.strict:
        try:
            selected_examples = load_supervision_examples(
                fewshot_dir, family=options.family, task=options.task, count=options.n
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    else:
        selected_examples = pick(options.family, options.task, options.n, examples=examples)
    if len(selected_examples) < options.n:
        print(
            f"fewshot_select: only {len(selected_examples)} of {options.n} exemplar(s) available for {options.family}/{options.task}",
            file=sys.stderr,
        )
    text = examples_text(
        selected_examples,
        family=options.family,
        task=options.task,
        bank=fewshot_dir,
        max_images=options.max_images,
        images_as=options.images_as,
    )
    if text:
        print(text)
    return 0


def ledger(argv=None):
    parser = argparse.ArgumentParser(
        description="Render previous intervention attempts for a selected window."
    )
    parser.add_argument("directory")
    parser.add_argument("window", type=int)
    parser.add_argument("attempt", type=int)
    args = parser.parse_args(argv)
    from robouse_rsi.evaluation.records.attempts import ledger

    print(ledger(args.directory, args.window, args.attempt))
    return 0


def build_reference_parser():
    parser = argparse.ArgumentParser(description="Command-line arguments for memory reference.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    builder = subparsers.add_parser("build")
    builder.add_argument("--task", required=True)
    builder.add_argument("--source", required=True, type=Path)
    builder.add_argument("--source-sha256", required=True)
    builder.add_argument("--output", required=True, type=Path)
    builder.add_argument("--horizon", required=True, type=int)
    builder.add_argument(
        "--chunks", type=int, default=command_default("memory.reference.build", "chunks")
    )
    builder.add_argument(
        "--source-id",
        help="Portable source path relative to the data root; defaults to runtime-data/<task>/train/<file>",
    )
    builder.add_argument("--selected-starts", help="Comma-separated exact TRAIN action starts")
    builder.add_argument("--reference-setting-id")
    checker = subparsers.add_parser("verify")
    checker.add_argument("--reference", required=True, type=Path)
    checker.add_argument(
        "--chunks", type=int, default=command_default("memory.reference.verify", "chunks")
    )
    return parser


def reference(argv=None):
    parser = build_reference_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.datasets.reference import run_from_options

    return run_from_options(options)


def build_select_parser():
    cli_defaults = command_defaults("memory.select")
    parser = argparse.ArgumentParser()
    parser.add_argument("--instruction", default=cli_defaults["instruction"])
    parser.add_argument("--situation", default=cli_defaults["situation"])
    parser.add_argument("--limit", type=int, default=cli_defaults["limit"])
    parser.add_argument("--task-slots", type=int, default=cli_defaults["task_slots"])
    parser.add_argument(
        "--kind",
        choices=["pnp", "mech"],
        default=cli_defaults["kind"],
        help="pnp: the instruction's fixture words are locations, not the subject; drop them",
    )
    parser.add_argument("--query", help="v1 compatibility: whole query as situation")
    parser.add_argument("--task", help="Include experience scoped to this exact task")
    parser.add_argument("--task-class", help="Include experience scoped to this exact task class")
    parser.add_argument(
        "--index",
        action="store_true",
        help="print every visible lesson as a one-line title index (first window of an episode)",
    )
    parser.add_argument(
        "--prim-slots",
        type=int,
        default=cli_defaults["prim_slots"],
        help="reserve this many slots for primitive/infra lessons (intervention time)",
    )
    return parser


def select(argv=None):
    parser = build_select_parser()
    options = parser.parse_args(argv)

    from robouse_rsi.config.context.memory import bank_root
    from robouse_rsi.context.assembly.experience import experience_text
    from robouse_rsi.context.memory.definition.query import MemoryQuery, MemoryScope
    from robouse_rsi.context.memory.ingestion.experience import load_experiences
    from robouse_rsi.context.retrieval.experience import retrieve, visible_entries

    scopes = [MemoryScope()]
    if options.task:
        scopes.append(MemoryScope("task", options.task))
    if options.task_class:
        scopes.append(MemoryScope("task_class", options.task_class))
    query = MemoryQuery(
        options.instruction,
        options.query if options.query and not options.instruction else options.situation,
        options.kind,
        options.limit,
        options.task_slots,
        options.prim_slots,
        tuple(scopes),
    )
    entries = load_experiences(bank_root(os.environ))
    selected = (
        visible_entries(entries, query)
        if options.index
        else tuple(match.entry for match in retrieve(entries, query).matches)
    )
    text = experience_text(selected, index=options.index)
    if text:
        print(text)
    return 0


def corpus(argv=None):
    parser = argparse.ArgumentParser(
        description="Inspect or import a layered experience corpus without rewriting its contents."
    )
    parser.add_argument("operation", choices=("snapshot", "import"))
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    from robouse_rsi.context.knowledge.corpus import ExperienceCorpus, import_corpus

    if args.operation == "import":
        if args.output is None:
            parser.error("import requires --output")
        value = import_corpus(args.root, args.output)
    else:
        value = ExperienceCorpus(args.root).snapshot()
        if args.output:
            with args.output.open("x") as stream:
                json.dump(value, stream, indent=2)
    print(json.dumps(value, indent=2))
    return 0


def freeze(argv=None):
    parser = argparse.ArgumentParser(
        description="Export a grounded relative plan from a successful episode's perception and action records."
    )
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--task", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--refine-camera", choices=("cam_left_wrist", "cam_right_wrist"))
    args = parser.parse_args(argv)
    from robouse_rsi.learning.plans.frozen_plan import freeze_plan

    print(
        json.dumps(
            freeze_plan(args.run, args.task, args.output, refine_camera=args.refine_camera),
            indent=2,
        )
    )
    return 0
