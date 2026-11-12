"""Locate extracted data independently of experiment logs."""

import json
from pathlib import Path


def dataset_directory(run):
    run = Path(run).resolve()
    path = run / "manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else {}
    store = manifest.get("dataset_store")
    if not store:
        return run
    collection = Path(store["root"]).expanduser().resolve()
    directory = (collection / "sources" / store["source"]).resolve()
    if not directory.is_relative_to(collection / "sources"):
        raise ValueError("Dataset source leaves its collection")
    return directory


def collection_directory(run):
    run = Path(run).resolve()
    manifest = json.loads((run / "manifest.json").read_text())
    return Path(manifest["dataset_store"]["root"]) if manifest.get("dataset_store") else run
