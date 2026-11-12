"""Inspect reference methods and create local workflow packages."""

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
        description="Create openrsi/methods/NAME from the tested example."
    )
    parser.add_argument("name")
    args = parser.parse_args(argv)
    try:
        directory = create(args.name)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(directory)
    print(f"openrsi agent --config {shlex.quote(str(directory / 'settings.json'))} --dry-run")
    return 0
