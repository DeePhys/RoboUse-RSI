"""Native-method evaluation with optional RoboScope Kit acceleration or comparison."""

import argparse
import json
from pathlib import Path


def evaluate(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--config", type=Path)
    source.add_argument("--report", type=Path, help="Refresh a running or finished evaluation report")
    parser.add_argument("--acceleration", choices=("on", "off", "compare"),
                        help="Override config: on shares policy weights and allows parallel cases; "
                             "off runs serial private services; compare runs both (default)")
    parser.add_argument("--output", type=Path, help="Override the run output directory")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    if args.report and (args.acceleration is not None or args.output is not None
                        or args.dry_run or args.resume):
        parser.error("--report cannot be combined with run options")
    from openrsi.evaluation.comparison.acceleration import load_config, report, run

    if args.report:
        print(json.dumps(report(args.report.resolve()), indent=2, ensure_ascii=False))
        return 0
    config = load_config(args.config)
    if args.acceleration is not None:
        config["acceleration"] = args.acceleration
    if args.output is not None:
        config["output"] = str(args.output.expanduser().resolve())
    if args.dry_run:
        from openrsi.evaluation.comparison.preflight import check_runtime_dependencies

        errors = check_runtime_dependencies(config["machine"], config["methods"])
        if errors:
            parser.exit(1, json.dumps({"preflight_errors": errors}, indent=2) + "\n")
        print(json.dumps(config, indent=2, ensure_ascii=False))
        return 0
    return run(config, resume=args.resume)
