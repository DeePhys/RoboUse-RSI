"""CLI command handlers for memory; no domain implementation lives here."""

from __future__ import annotations

import argparse
from pathlib import Path

from robouse_rsi.config.cli_defaults import command_default


def build_annotate_parser():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default=command_default("memory.annotate", "family"))
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--model", default=command_default("memory.annotate", "model"))
    ap.add_argument(
        "--engine",
        choices=["api", "qwen"],
        default=command_default("memory.annotate", "engine"),
        help="qwen: annotate with the local Qwen on the H20 (free, same model that judges)",
    )
    return ap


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

    ap = argparse.ArgumentParser()
    ap.add_argument("--family", required=True)
    ap.add_argument("--seed", type=int, default=command_default("memory.build", "seed"))
    ap.add_argument("--top", type=int, default=command_default("memory.build", "top"))
    ap.add_argument("--top-pass", type=int, default=command_default("memory.build", "top_pass"))
    ap.add_argument("--out", default=str(external_assets() / "data/fewshot_bank"))
    return ap


def build(argv=None):
    parser = build_build_parser()
    options = parser.parse_args(argv)
    from robouse_rsi.runtime.datasets.fewshot import run_from_options

    return run_from_options(options)


def build_fewshot_parser():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default=command_default("memory.fewshot", "family"))
    ap.add_argument("--task", default=command_default("memory.fewshot", "task"))
    ap.add_argument("--n", type=int, default=command_default("memory.fewshot", "n"))
    ap.add_argument("--check", action="store_true", help="verify every task gets n=1,2,3 exemplars")
    ap.add_argument(
        "--strict", action="store_true", help="require exactly n approved examples and all images"
    )
    ap.add_argument(
        "--max-images",
        type=int,
        default=command_default("memory.fewshot", "max_images"),
        help="cap on pictures in the whole block (0 = no cap); context frames go first, then checkpoints",
    )
    ap.add_argument(
        "--images-as",
        choices=["markers", "paths"],
        default=command_default("memory.fewshot", "images_as"),
    )
    return ap


def fewshot(argv=None):
    parser = build_fewshot_parser()
    options = parser.parse_args(argv)
    import glob
    import os

    from robouse_rsi.config.memory import defaults, fewshot_root
    from robouse_rsi.context.assembly.examples import examples_text
    from robouse_rsi.context.memory.ingestion.examples import load_examples
    from robouse_rsi.context.selection.fewshot_select import pick
    from robouse_rsi.context.selection.supervision_examples import load_supervision_examples

    bank = fewshot_root(os.environ)
    examples = load_examples(bank)
    a = options
    if a.check:
        tasks = sorted(
            {d.rstrip("/").split("/")[-2] for d in glob.glob(f"{bank}/*/*/*/")}
            | set(defaults()["coverage_tasks"])
        )
        bad = 0
        for fam in ("cosmos", "pi05"):
            for t in tasks:
                for n in (1, 2, 3):
                    if a.strict:
                        try:
                            pk = load_supervision_examples(bank, family=fam, task=t, count=n)
                        except (OSError, ValueError):
                            pk = ()
                    else:
                        pk = pick(fam, t, n, examples=examples)
                    if len(pk) < n:
                        bad += 1
                    if n == 2:
                        print(
                            f"{fam:6s} {t:24s} n=2 -> "
                            + ", ".join(
                                f"{k}:{'same' if tt == t else tt}{'' if ff == fam else '(' + ff + ')'}"
                                for entry in pk
                                for tt, ff, k in [
                                    (
                                        entry.scope.key,
                                        entry.content.data["family"],
                                        entry.content.data["kind"],
                                    )
                                ]
                            )
                        )
        print("SHORTFALLS:", bad)
        return 1 if bad else 0
    if options.strict and options.n < 0:
        parser.error("--n must be nonnegative")
    if options.n <= 0:
        return 0
    if options.strict:
        try:
            picks = load_supervision_examples(
                bank, family=options.family, task=options.task, count=options.n
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    else:
        picks = pick(options.family, options.task, options.n, examples=examples)
    if len(picks) < options.n:
        import sys

        print(
            f"fewshot_select: only {len(picks)} of {options.n} exemplar(s) available for {options.family}/{options.task}",
            file=sys.stderr,
        )
    text = examples_text(
        picks,
        family=options.family,
        task=options.task,
        bank=bank,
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
    from robouse_rsi.orchestration.recovery.execution.attempts import ledger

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
    ap = argparse.ArgumentParser()
    ap.add_argument("--instruction", default=command_default("memory.select", "instruction"))
    ap.add_argument("--situation", default=command_default("memory.select", "situation"))
    ap.add_argument("--limit", type=int, default=command_default("memory.select", "limit"))
    ap.add_argument(
        "--task-slots", type=int, default=command_default("memory.select", "task_slots")
    )
    ap.add_argument(
        "--kind",
        choices=["pnp", "mech"],
        default=command_default("memory.select", "kind"),
        help="pnp: the instruction's fixture words are locations, not the subject; drop them",
    )
    ap.add_argument("--query", help="v1 compatibility: whole query as situation")
    ap.add_argument("--task", help="Include experience scoped to this exact task")
    ap.add_argument("--task-class", help="Include experience scoped to this exact task class")
    ap.add_argument(
        "--index",
        action="store_true",
        help="print every visible lesson as a one-line title index (first window of an episode)",
    )
    ap.add_argument(
        "--prim-slots",
        type=int,
        default=command_default("memory.select", "prim_slots"),
        help="reserve this many slots for primitive/infra lessons (intervention time)",
    )
    return ap


def select(argv=None):
    parser = build_select_parser()
    options = parser.parse_args(argv)
    import os

    from robouse_rsi.config.memory import bank_root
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
    import json

    parser = argparse.ArgumentParser(
        description="Inspect or import a layered experience corpus without rewriting its contents."
    )
    parser.add_argument("operation", choices=("snapshot", "import"))
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    from robouse_rsi.context.knowledge.corpus import import_corpus
    from robouse_rsi.context.memory.storage.corpus import ExperienceCorpus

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
    import json

    parser = argparse.ArgumentParser(
        description="Export a grounded relative plan from an actual tool/perception trace."
    )
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--task", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--refine-camera", choices=("cam_left_wrist", "cam_right_wrist"))
    args = parser.parse_args(argv)
    from robouse_rsi.learning.distillation.frozen_plan import freeze_plan

    print(
        json.dumps(
            freeze_plan(args.run, args.task, args.output, refine_camera=args.refine_camera),
            indent=2,
        )
    )
    return 0
