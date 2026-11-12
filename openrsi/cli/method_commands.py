"""Inspect reference methods and copy editable component presets."""

import argparse
import json
import shlex

from openrsi.config.documents import load_mapping
from openrsi.methods.catalog import available, create, describe


def list_methods(argv=None):
    parser = argparse.ArgumentParser(description="List method packages without starting services.")
    parser.parse_args(argv)
    for method in available():
        print(f"{method.name:16} {method.description}")
    return 0


def show(argv=None):
    parser = argparse.ArgumentParser(description="Show a method's settings and existing CLI entry.")
    parser.add_argument("name")
    args = parser.parse_args(argv)
    try:
        method = describe(args.name)
        print(
            json.dumps(
                {
                    "name": method.name,
                    "description": method.description,
                    "command": shlex.join(["openrsi", *method.arguments()]),
                    "settings_path": str(method.settings_path),
                    "settings": load_mapping(method.settings_path),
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
        description="Create openrsi/methods/NAME by composing existing components."
    )
    parser.add_argument("name")
    parser.add_argument("--from", dest="source", default="example", help="Source method preset")
    args = parser.parse_args(argv)
    try:
        directory = create(args.name, source=args.source)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(directory)
    method = describe(args.name, root=directory.parent)
    print(shlex.join(["openrsi", *method.arguments()]))
    return 0
