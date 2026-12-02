"""Offline artifact organization with verified references and recoverable directory swap."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

from robouse_rsi.core.recording import SCHEMA_VERSION
from robouse_rsi.runtime.recording.artifact_format import (
    decode_base64_image,
    json_document,
    pretty_json,
)


def _write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".rewrite")
    temporary.write_bytes(body)
    temporary.replace(path)  # Never modify a hard link to the original experiment in place.


def _fingerprint(root):
    result = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("Organizing records containing symlinks is not supported")
        if path.is_file():
            stat = path.stat()
            result[path.relative_to(root).as_posix()] = (
                stat.st_ino,
                stat.st_size,
                stat.st_mtime_ns,
            )
    return result


def organize_artifacts(directory):
    """Organize one finished schema-1 experiment; retain its original root as backup."""
    root = Path(directory).resolve()
    manifest = json.loads((root / "manifest.json").read_text())
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported experiment schema")
    status = json.loads((root / "result.json").read_text()).get("execution", {}).get("status")
    if status not in {"completed", "error", "interrupted", "budget_exhausted"}:
        raise ValueError("Only finished experiments can be organized")
    with (root / ".recording.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        before = _fingerprint(root)
        pending_text = any(
            json_document(path.read_bytes()) is not None
            or decode_base64_image(path.read_bytes()) is not None
            for path in (root / "artifacts/text").glob("*.txt")
        )
        flat_files = any(path.is_file() for path in (root / "artifacts").glob("*"))
        if (
            manifest.get("recording", {}).get("artifact_layout") == "typed-v1"
            and not pending_text
            and not flat_files
        ):
            return {"run": str(root), "changed": False}
        stage = Path(tempfile.mkdtemp(prefix=f".{root.name}-organize-", dir=root.parent))
        try:
            shutil.copytree(root, stage, dirs_exist_ok=True, copy_function=os.link)
            shutil.rmtree(stage / "artifacts", ignore_errors=True)
            (stage / "artifacts").mkdir()
            (stage / ".artifact-index.json").unlink(missing_ok=True)
            migration = _Migration(root, stage, manifest)
            for name in before:
                if name.startswith("artifacts/"):
                    migration.artifact(name)
            for name in before:
                if name.startswith(("artifacts/", "debug/")):
                    continue
                path = root / name
                if path.suffix == ".json":
                    value = migration.rewrite(json.loads(path.read_bytes()))
                    if name == "manifest.json":
                        value.setdefault("recording", {})["artifact_layout"] = "typed-v1"
                    _write(stage / name, pretty_json(value))
                elif path.suffix == ".jsonl":
                    rows = [
                        migration.rewrite(json.loads(line))
                        for line in path.read_text().splitlines()
                        if line.strip()
                    ]
                    body = "".join(
                        json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n" for row in rows
                    )
                    _write(stage / name, body.encode())
                elif path.suffix in {".yaml", ".yml"}:
                    import yaml

                    original = yaml.safe_load(path.read_text())
                    rewritten = migration.rewrite(original)
                    if original != rewritten:
                        _write(
                            stage / name,
                            yaml.safe_dump(rewritten, allow_unicode=True, sort_keys=False).encode(),
                        )
            migration.verify()
            if _fingerprint(root) != before:
                raise RuntimeError(
                    "Experiment changed during organization; original left untouched"
                )
            backup = root.parent / ".artifact-backups" / f"{root.name}-{uuid4().hex}"
            backup.parent.mkdir(exist_ok=True)
            root.rename(backup)
            try:
                stage.rename(root)
            except BaseException:
                backup.rename(root)
                raise
            return {
                "run": str(root),
                "changed": True,
                "backup": str(backup),
                "files_before": sum(name.startswith("artifacts/") for name in before),
                "files_after": sum(p.is_file() for p in (root / "artifacts").rglob("*")),
                "formatted_json_texts": migration.formatted_texts,
                "decoded_base64_images": migration.decoded_images,
            }
        finally:
            if stage.exists():
                shutil.rmtree(stage)


class _Migration:
    def __init__(self, root, stage, manifest):
        self.root, self.stage = root, stage
        self.cache, self.pending = {}, set()
        self.formatted_texts = 0
        self.decoded_images = 0
        self.code = {
            v["artifact_ref"]
            for v in manifest.get("code", {}).get("untracked_sources", {}).values()
        }

    def load(self, name):
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root / "artifacts"):
            raise ValueError("Artifact reference leaves its experiment")
        return path, path.read_bytes()

    def save(self, data, suffix, group=None):
        from robouse_rsi.runtime.recording.artifacts import write_artifact

        return write_artifact(
            self.stage,
            data,
            suffix,
            lambda path, value: _write(path, pretty_json(value)),
            group=group,
        )

    def artifact(self, name, *, original=False):
        original = original or name.startswith("artifacts/text/originals/")
        key = (name, original)
        if key in self.cache:
            return self.cache[key]
        if key in self.pending:
            raise ValueError("Cyclic artifact references")
        self.pending.add(key)
        path, body = self.load(name)
        group = "text/originals" if original else "code" if name in self.code else None
        image = decode_base64_image(body) if group is None and path.suffix == ".txt" else None
        if image is not None:
            decoded, suffix = image
            result = {**self.save(decoded, suffix), "encoding": "base64"}
            self.decoded_images += 1
        elif group is None and path.suffix == ".json":
            result = self.save(pretty_json(self.rewrite(json.loads(body))), ".json")
        elif (
            group is None
            and path.suffix == ".txt"
            and (document := json_document(body)) is not None
        ):
            source = {**self.save(body, ".txt", group="text/originals"), "encoding": "text"}
            result = {
                **self.save(pretty_json(self.rewrite(document)), ".json"),
                "source_ref": source,
            }
            self.formatted_texts += 1
        else:
            result = self.save(body, path.suffix, group=group)
        self.cache[key] = result
        self.pending.remove(key)
        return result

    def rewrite(self, value):
        if isinstance(value, list):
            return [self.rewrite(item) for item in value]
        if not isinstance(value, dict):
            return value
        if "artifact_ref" in value:
            _, body = self.load(value["artifact_ref"])
            if hashlib.sha256(body).hexdigest() != value.get("sha256"):
                raise ValueError("Artifact digest mismatch; original left untouched")
            result = {
                k: self.rewrite(v)
                for k, v in value.items()
                if k not in {"artifact_ref", "sha256", "source_ref"}
            }
            converted = self.artifact(value["artifact_ref"])
            if converted.get("encoding") == "base64" and value.get("encoding") not in {
                "text",
                "base64",
            }:
                converted = self.artifact(value["artifact_ref"], original=True)
            result.update(converted)
            if "source_ref" in value:
                source = value["source_ref"]
                _, raw = self.load(source["artifact_ref"])
                if hashlib.sha256(raw).hexdigest() != source["sha256"]:
                    raise ValueError("Original text digest mismatch")
                result["source_ref"] = {
                    **self.artifact(source["artifact_ref"], original=True),
                    "encoding": "text",
                }
            return result
        return {key: self.rewrite(item) for key, item in value.items()}

    def verify(self):
        checked = set()

        def visit(value):
            if isinstance(value, list):
                for item in value:
                    visit(item)
            elif isinstance(value, dict):
                if "artifact_ref" in value:
                    relative = value["artifact_ref"]
                    path = (self.stage / relative).resolve()
                    if not path.is_relative_to(self.stage / "artifacts"):
                        raise ValueError("Migrated reference leaves its experiment")
                    body = path.read_bytes()
                    if hashlib.sha256(body).hexdigest() != value["sha256"]:
                        raise ValueError("Migrated artifact digest mismatch")
                    if relative not in checked and path.suffix == ".json":
                        checked.add(relative)
                        visit(json.loads(body))
                for item in value.values():
                    visit(item)

        for path in self.stage.rglob("*"):
            if "debug" in path.relative_to(self.stage).parts:
                continue
            if path.suffix == ".json":
                visit(json.loads(path.read_bytes()))
            elif path.suffix == ".jsonl":
                for line in path.read_text().splitlines():
                    if line.strip():
                        visit(json.loads(line))
