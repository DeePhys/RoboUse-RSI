"""Read versioned experiment evidence without importing execution code."""

import base64
import hashlib
import io
import json
from pathlib import Path

from robouse_rsi.core.recording import CATEGORIES, SCHEMA_VERSION
from robouse_rsi.core.recording_format import is_interaction_layout
from robouse_rsi.evaluation.records.interaction_records import read_episode_events


def resolve_artifact(root, value):
    root = Path(root).resolve()
    if isinstance(value, list):
        return [resolve_artifact(root, v) for v in value]
    if not isinstance(value, dict):
        return value
    if "robot_ref" in value:
        from robouse_rsi.evaluation.records.training_records import dataset_cell

        return dataset_cell(root, value)
    if "artifact_ref" not in value:
        return {k: resolve_artifact(root, v) for k, v in value.items()}
    path = (root / value["artifact_ref"]).resolve()
    if not path.is_relative_to(root / "artifacts"):
        raise ValueError("Artifact reference leaves its experiment")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != value["sha256"]:
        raise ValueError("Artifact digest mismatch")
    encoding = value.get("encoding")
    if encoding == "json":
        return resolve_artifact(root, json.loads(data))
    if encoding == "base64":
        return base64.b64encode(data).decode("ascii")
    if encoding == "bytes":
        return data
    if encoding == "text":
        if "source_ref" in value:
            return resolve_artifact(root, value["source_ref"])
        return data.decode()
    if encoding == "data_url":
        return value["header"] + "," + base64.b64encode(data).decode()
    if encoding == "ndarray":
        import numpy as np

        if path.suffix == ".png":
            from PIL import Image

            array = np.array(Image.open(io.BytesIO(data)))
        else:
            array = np.load(io.BytesIO(data), allow_pickle=False)
        if list(array.shape) != value["shape"] or array.dtype.str != value["dtype"]:
            raise ValueError("Array metadata mismatch")
        return array
    return str(path)


def events(root, *, episode_id=None, category=None, resolve=False, live=False):
    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_text())
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported experiment schema")
    is_interaction_layout(manifest)
    if category is not None and category not in CATEGORIES:
        raise ValueError("Unknown event category")
    identifiers = manifest["episodes"] if episode_id is None else [episode_id]
    if set(identifiers) - set(manifest["episodes"]):
        raise ValueError("Unknown episode")
    rows = []
    for identifier in identifiers:
        rows.extend(
            read_episode_events(
                root / "episodes" / identifier,
                category=category,
                storage=manifest.get("recording", {}).get("storage"),
                live=live,
            )
        )
    rows.sort(key=lambda row: row["sequence"])
    return [resolve_artifact(root, row) for row in rows] if resolve else rows


def summary(root):
    root = Path(root)
    result = json.loads((root / "result.json").read_text())
    return {
        "run": str(root),
        "schema_version": SCHEMA_VERSION,
        "result": result,
        "episodes": [
            json.loads(p.read_text()) for p in sorted((root / "episodes").glob("*/result.json"))
        ],
        "videos": [str(p) for p in sorted((root / "media").rglob("*.mp4"))],
    }


def export_timeline(root, output):
    """UI-ready timeline; keeps large evidence behind content-addressed references."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps({**summary(root), "events": events(root)}, ensure_ascii=False, indent=2) + "\n"
    )
