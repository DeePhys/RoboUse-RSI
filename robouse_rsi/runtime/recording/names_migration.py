"""Rename finished recordings and references atomically, without duplicating payloads."""

import fcntl
import hashlib
import json
import os
import shutil
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from robouse_rsi.core.recording.format import LAYOUT
from robouse_rsi.runtime.recording.artifact_format import pretty_json
from robouse_rsi.runtime.recording.artifact_migration import _fingerprint, _write
from robouse_rsi.runtime.recording.artifacts import artifact_index
from robouse_rsi.runtime.recording.names import artifact_name, interaction_index, interaction_name

_OPAQUE = {
    "prompt",
    "text",
    "content",
    "value",
    "raw_text",
    "arguments",
    "execution_note",
    "original_name",
}


def _acquire(lock):
    # A live dashboard can briefly hold a shared read lock on a finished run.
    deadline = time.monotonic() + 10
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError as exc:
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    "Recording is busy; retry after its reader/writer finishes"
                ) from exc
            time.sleep(0.05)


def organize_record_names(directory):
    root = Path(directory).resolve()
    with (
        (root / ".recording.lock").open("a+") as lock,
        (root / ".artifact.lock").open("a+") as artifacts_lock,
    ):
        _acquire(lock)
        _acquire(artifacts_lock)
        manifest = json.loads((root / "manifest.json").read_text())
        status = json.loads((root / "result.json").read_text())["execution"]["status"]
        if status in {"running", "not_started", "incomplete"}:
            raise ValueError("Only finished experiments can be renamed")
        if manifest["recording"].get("storage") != LAYOUT:
            raise ValueError("Readable naming requires interactions-v1")
        if manifest["recording"].get("file_naming") == "ordered-v1":
            return {"changed": False, "run": str(root)}
        before = _fingerprint(root)
        mapping, records, counters = {}, [], defaultdict(int)
        for episode in manifest["episodes"]:
            for category in sorted((root / "episodes" / episode).iterdir()):
                if not category.is_dir():
                    continue
                documents = []
                for path in category.glob("*.json"):
                    document = json.loads(path.read_text())
                    if document.get("format") == LAYOUT:
                        documents.append(
                            (min(e["sequence"] for e in document["events"]), path, document)
                        )
                for number, (sequence, path, document) in enumerate(sorted(documents), 1):
                    relative = path.relative_to(root).as_posix()
                    target = path.parent / interaction_name(number, document["operation"])
                    mapping[relative] = target.relative_to(root).as_posix()
                    records.append((sequence, document))
        # Attachments follow their first recorded reference; shared content keeps one name.
        ordered = []
        seen = set()

        def references(value):
            if isinstance(value, dict):
                ref = value.get("artifact_ref")
                if ref and ref not in seen:
                    path = (root / ref).resolve()
                    if not path.is_relative_to(root / "artifacts") or not path.is_file():
                        raise ValueError(f"Invalid artifact reference: {ref}")
                    seen.add(ref)
                    ordered.append(ref)
                for child in value.values():
                    references(child)
            elif isinstance(value, list):
                for child in value:
                    references(child)

        for _, document in sorted(records, key=lambda pair: pair[0]):
            references(document)
        references(manifest)
        ordered.extend(
            name for name in sorted(before) if name.startswith("artifacts/") and name not in seen
        )
        for relative in ordered:
            path = Path(relative)
            group = path.parent.relative_to("artifacts").as_posix()
            counters[group] += 1
            mapping[relative] = str(
                path.parent / artifact_name(group, counters[group], path.suffix)
            )
        with tempfile.TemporaryDirectory(
            prefix=".robouse-rsi-names-", dir=root.parent
        ) as temporary:
            stage = Path(temporary) / "run"
            shutil.copytree(root, stage, copy_function=os.link)
            # Remove links in staging only, allowing arbitrary source/target name overlap.
            for relative in mapping:
                (stage / relative).unlink()
            migrated, pending = {}, set()

            def artifact(relative):
                if relative in migrated:
                    return migrated[relative]
                if relative in pending:
                    raise ValueError("Cyclic artifact references")
                pending.add(relative)
                body = (root / relative).read_bytes()
                if relative.startswith("artifacts/json/") and relative.endswith(".json"):
                    body = pretty_json(rewrite(json.loads(body)))
                destination = mapping[relative]
                _write(stage / destination, body)
                value = {"artifact_ref": destination, "sha256": hashlib.sha256(body).hexdigest()}
                migrated[relative] = value
                pending.remove(relative)
                return value

            def rewrite(value, key=None):
                if isinstance(value, dict):
                    result = {k: rewrite(v, k) for k, v in value.items()}
                    if "artifact_ref" in value:
                        result.update(artifact(value["artifact_ref"]))
                    return result
                if isinstance(value, list):
                    return [rewrite(v, key) for v in value]
                if isinstance(value, str) and key not in _OPAQUE:
                    return mapping.get(value, value)
                return value

            for relative in ordered:
                artifact(relative)
            for relative in before:
                if relative.startswith("artifacts/") or relative in {".artifact-index.json"}:
                    continue
                path = root / relative
                target = stage / mapping.get(relative, relative)
                if path.suffix == ".json":
                    original = json.loads(path.read_text())
                    value = rewrite(original)
                    if relative == "manifest.json":
                        value["recording"]["file_naming"] = "ordered-v1"
                    if value != original or relative in mapping:
                        _write(target, pretty_json(value))
                elif path.suffix in {".yaml", ".yml"}:
                    import yaml

                    original = yaml.safe_load(path.read_text())
                    value = rewrite(original)
                    if value != original:
                        _write(
                            target,
                            yaml.safe_dump(value, allow_unicode=True, sort_keys=False).encode(),
                        )
            # Rebuild private lookup state; IDs remain internal, filenames stay readable.
            (stage / ".artifact-index.json").unlink(missing_ok=True)
            _write(stage / ".artifact-index.json", pretty_json(artifact_index(stage)))
            categories = {
                str(Path(name).parent) for name in mapping if name.startswith("episodes/")
            }
            for relative in categories:
                path = stage / relative
                (path / ".recording-index").unlink(missing_ok=True)
                _write(path / ".recording-index", pretty_json(interaction_index(path)))
            for path in stage.rglob("*.json"):
                if path.is_relative_to(stage / "artifacts"):
                    continue

                def verify(value):
                    if isinstance(value, dict):
                        if "artifact_ref" in value:
                            data = (stage / value["artifact_ref"]).read_bytes()
                            if hashlib.sha256(data).hexdigest() != value["sha256"]:
                                raise ValueError("Renamed artifact digest mismatch")
                        for child in value.values():
                            verify(child)
                    elif isinstance(value, list):
                        for child in value:
                            verify(child)

                verify(json.loads(path.read_text()))
            if _fingerprint(root) != before:
                raise RuntimeError("Recording changed while renaming; original retained")
            backup = Path(temporary) / "original"
            root.rename(backup)
            try:
                stage.rename(root)
            except BaseException:
                backup.rename(root)
                raise
        return {
            "changed": True,
            "run": str(root),
            "interaction_files": sum(name.startswith("episodes/") for name in mapping),
            "attachment_files": len(ordered),
        }
