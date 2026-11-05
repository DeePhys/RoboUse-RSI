"""CLI output formatting, separate from transport and domain operations."""

import json


def emit(obj) -> None:
    print(json.dumps(obj, separators=(",", ":"), default=str))
