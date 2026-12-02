"""Readers for saved run metadata and JSONL logs, including legacy ICL layouts."""

import json
from pathlib import Path


def read_object(path):
    path = Path(path)
    if not path.exists():
        return {}
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def read_rows(path, *, live=False):
    """Only live progress may ignore a partially written final JSONL record."""
    lines = Path(path).read_text().splitlines(keepends=True)
    rows = []
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            if live and index == len(lines) - 1 and not line.endswith("\n"):
                break
            raise
    return rows


def run_directories(batch):
    root = Path(batch).resolve()
    if (root / "manifest.json").is_file() or (root / "run.json").is_file():
        return [root]
    runs = sorted(
        {p.parent for pattern in ("*/manifest.json", "*/run.json") for p in root.glob(pattern)}
    )
    if not runs:
        raise ValueError(f"No manifest.json or run.json found in {root} or its immediate children")
    return runs


def log_rows(run, filename, *, live=False):
    return [row for path in sorted(Path(run).rglob(filename)) for row in read_rows(path, live=live)]


def run_metadata(run):
    record = read_object(Path(run) / "run.json")
    arguments = record.get("arguments") or {}
    harness = record.get("harness") or read_object(Path(run) / "harness.json")
    return {
        "task": record.get("task") or record.get("robodojo_task") or arguments.get("task"),
        "backend": record.get("provider") or record.get("backend") or arguments.get("provider"),
        "model": record.get("model") or harness.get("model") or arguments.get("model"),
        "reasoning_effort": harness.get("reasoning_effort") or arguments.get("reasoning_effort"),
    }
