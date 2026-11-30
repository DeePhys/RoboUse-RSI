"""Prepare, inspect and launch the evaluated PyRUA-Lean and HexaShell baselines."""

import argparse
import json
from pathlib import Path

from robouse_rsi.reproduction import runtime


def run_reference(root, method, arguments, *, python=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--robot", choices=("robodojo", "robocasa"), default="robodojo")
    parser.add_argument("--output", type=Path)
    options, _ = parser.parse_known_args(arguments)
    output = options.output.expanduser().absolute() if options.output is not None else None
    return runtime.launch(
        root, method, arguments, robot=options.robot, output=output, python=python
    )


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    operations = parser.add_subparsers(dest="operation", required=True)
    operations.add_parser("show", help="Print source pins and the recorded experiment protocols")
    prepare = operations.add_parser("prepare", help="Create a new frozen runtime checkout")
    prepare.add_argument("--root", type=Path, required=True)
    prepare.add_argument(
        "--robodojo", action="store_true", help="Install RoboDojo/IsaacLab patches"
    )
    prepare.add_argument(
        "--robocasa", action="store_true", help="Install the pinned RPent checkout"
    )
    verify = operations.add_parser(
        "verify", help="Verify code hashes without starting an experiment"
    )
    verify.add_argument("--root", type=Path, required=True)
    for name in ("pyrualean", "hexashell"):
        launch = operations.add_parser(name, help=f"Run the evaluated {name} implementation")
        launch.add_argument("--root", type=Path, required=True)
        launch.add_argument("--python", help="Interpreter for the reference CLI")
        launch.add_argument(
            "arguments", nargs=argparse.REMAINDER, help="Original CLI options after --"
        )
    args = parser.parse_args(argv)
    if args.operation == "show":
        result = runtime.manifest()
    elif args.operation == "prepare":
        result = runtime.prepare(args.root, robodojo=args.robodojo, robocasa=args.robocasa)
    elif args.operation == "verify":
        result = runtime.verify(args.root)
    else:
        arguments = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
        return run_reference(args.root, args.operation, arguments, python=args.python)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
