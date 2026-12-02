import json

from robouse_rsi.integrations.benchmarks.references.robodojo.reference_build import build, verify


def run_from_options(args):
    starts = (
        [int(value) for value in args.selected_starts.split(",")]
        if args.command == "build" and args.selected_starts
        else None
    )
    if args.command == "build":
        result = build(
            args.task,
            args.source,
            args.output,
            args.source_sha256,
            args.horizon,
            args.chunks,
            args.source_id,
            starts,
            args.reference_setting_id,
        )
    else:
        result = verify(args.reference, chunks=args.chunks)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
