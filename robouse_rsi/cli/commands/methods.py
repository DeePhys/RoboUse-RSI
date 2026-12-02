"""Inspect reference methods and copy editable component presets."""

import argparse
import json
import shlex

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.method.composition import with_component_file
from robouse_rsi.methods.catalog import available, create, describe


def list_methods(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m robouse_rsi methods list",
        description="List method packages without starting services.",
    )
    parser.parse_args(argv)
    for method in available():
        print(f"{method.name:16} {method.description}")
    return 0


def show(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m robouse_rsi methods show",
        description="Show a method's settings and existing CLI entry.",
    )
    parser.add_argument("name")
    args = parser.parse_args(argv)
    try:
        method = describe(args.name)
        print(
            json.dumps(
                {
                    "name": method.name,
                    "description": method.description,
                    "command": shlex.join(["python", "-m", "robouse_rsi", *method.arguments()]),
                    "settings_path": str(method.settings_path),
                    "settings": with_component_file(
                        load_mapping(method.settings_path), method.directory
                    ),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


def create_method(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m robouse_rsi methods create",
        description="Create robouse_rsi/methods/NAME by composing existing components.",
    )
    parser.add_argument("name")
    parser.add_argument("--from", dest="source", default="harness_vla", help="Source method preset")
    args = parser.parse_args(argv)
    try:
        directory = create(args.name, source=args.source)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(directory)
    method = describe(args.name, root=directory.parent)
    print(shlex.join(["python", "-m", "robouse_rsi", *method.arguments()]))
    return 0


def run(argv=None):
    from pathlib import Path

    from robouse_rsi.cli.main import main
    from robouse_rsi.runtime.launch.method import run_method

    parser = argparse.ArgumentParser(
        prog="python -m robouse_rsi methods run",
        description="Run a method's shared recipe and selected extensions.",
    )
    parser.add_argument("name", nargs="?")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if bool(args.name) == bool(args.config):
        parser.error("Choose a method name or --config")
    path = args.config if args.config else describe(args.name).settings_path
    result = run_method(path, main, dry_run=args.dry_run, output=args.output)
    if args.dry_run:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    return result
