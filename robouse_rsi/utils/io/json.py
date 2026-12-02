"""Atomic JSON replacement with explicit durability and formatting options."""

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any


def atomic_json(path, value, *, durable=False, sort_keys=False, ensure_ascii=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(
                value,
                stream,
                indent=2,
                sort_keys=sort_keys,
                ensure_ascii=ensure_ascii,
                allow_nan=False,
            )
            stream.write("\n")
            stream.flush()
            if durable:
                os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def atomic_write_json(path: Path, value: Mapping[str, Any]) -> None:
    """Durable, sorted mapping writer used by numeric evaluation products."""
    atomic_json(path, dict(value), durable=True, sort_keys=True, ensure_ascii=True)
