"""Versioned, atomic interaction files and content-addressed binary evidence."""

from __future__ import annotations

import base64
import fcntl
import json
import math
import os
import re
import subprocess
import tempfile
import threading
import time
import warnings
from contextlib import contextmanager
from dataclasses import asdict, fields, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np

from openrsi.analysis.interaction_records import interaction_paths, read_episode_events
from openrsi.analysis.token_usage import usage_metrics
from openrsi.core.recording import (
    CATEGORIES,
    SCHEMA_VERSION,
    ExperimentEvent,
    current_operation,
    recording_scope,
)
from openrsi.core.recording_format import LAYOUT, is_interaction_layout
from openrsi.runtime.recording_interactions import write_interaction
from openrsi.utils.artifact_files import (
    decode_base64_image,
)

_SECRET = re.compile(
    r"^(authorization|proxy.authorization|api.key|access.token|refresh.token|password|secret|token)$",
    re.I,
)
_TOKEN = re.compile(r"(?:sk-(?:proj-)?[A-Za-z0-9_-]{32,}|gh[pousr]_[A-Za-z0-9]{30,}|Bearer\s+\S+)")


def now():
    return datetime.now(timezone.utc).isoformat()


def redact(value):
    if is_dataclass(value) and not isinstance(value, type):
        value = {f.name: getattr(value, f.name) for f in fields(value)}
    if isinstance(value, dict):
        return {
            str(k): "[REDACTED]" if _SECRET.match(str(k)) else redact(v) for k, v in value.items()
        }
    if isinstance(value, (tuple, list)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return _TOKEN.sub("[REDACTED]", value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, np.generic):
        return value.item()
    return value


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        )
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def execution_status(reason):
    if reason in {"running", "not_started", "incomplete"}:
        return reason
    if reason in {"cancelled", "interrupted"}:
        return "interrupted"
    if "budget" in reason:
        return "budget_exhausted"
    if reason in {"error", "failed", "infrastructure_error", "scored_with_error"}:
        return "error"
    return "completed"


def task_result(verdict=None, source=None):
    value = asdict(verdict) if is_dataclass(verdict) else dict(verdict or {})
    success = value.get("success")
    if (
        type(success) is not bool
        or value.get("status") in {"running", "not_started"}
        or value.get("terminal") is False
    ):
        success = None
    score = value.get("score")
    if score is None and isinstance(value.get("metrics"), dict):
        score = value["metrics"].get("episode_score")
    return {"success": success, "source": source, "score": score, "details": value}


class ExperimentRecorder:
    """One output root, attachable by child processes; sequence allocation is locked."""

    def __init__(self, directory, config=None, *, mode="standard", attach=False, metadata=None):
        if mode not in {"standard", "replay", "debug"}:
            raise ValueError("Recording mode must be standard, replay or debug")
        self.root = Path(directory).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._temporary = None
        self._owns_recording = not attach
        self._closed = False
        manifest = self.root / "manifest.json"
        if attach:
            self.manifest = json.loads(manifest.read_text())
            if self.manifest.get("schema_version") != SCHEMA_VERSION:
                raise ValueError("Unsupported experiment schema")
            is_interaction_layout(self.manifest)
            self.mode = self.manifest["recording"]["mode"]
        else:
            if manifest.exists():
                raise FileExistsError(manifest)
            self.mode = mode
            from openrsi.config.experiment import experiment_identity
            from openrsi.config.paths import datasets_root

            identity = experiment_identity(config)
            self.manifest = {
                "schema_version": SCHEMA_VERSION,
                "run_id": uuid4().hex,
                "name": identity["name"],
                "experiment": identity,
                "run_label": self.root.name,
                "created_at": now(),
                "recording": {
                    "mode": mode,
                    "dataset_root": str(
                        datasets_root(
                            (config or {}).get("recording", {}).get("dataset_root")
                            if isinstance(config or {}, dict)
                            else None
                        )
                    ),
                    "artifact_layout": "typed-v1",
                    "storage": LAYOUT,
                    "file_naming": "ordered-v1",
                    "target": os.environ.get(
                        "OPENRSI_RECORDING_PRIMARY",
                        (config or {}).get("recording", {}).get("primary", "both"),
                    )
                    if isinstance(config or {}, dict)
                    else "both",
                },
                "metadata": redact(metadata or {}),
                "episodes": [],
                "visibility": {
                    "sdk_internal_context": "not_observable",
                    "simulator_replay": "adapter_dependent",
                },
            }
            try:
                project = Path(__file__).resolve().parents[2]
                commit = (
                    subprocess.check_output(
                        ["git", "rev-parse", "HEAD"], cwd=project, stderr=subprocess.DEVNULL
                    )
                    .decode()
                    .strip()
                )
                patch = subprocess.check_output(
                    ["git", "diff", "HEAD", "--", "openrsi", "pyproject.toml", "environment"],
                    cwd=project,
                )
                self.manifest["code"] = {
                    "commit": commit,
                    "tracked_diff_ref": self.bytes(redact(patch.decode()).encode(), ".patch")
                    if patch
                    else None,
                    "scope": "tracked source; untracked code is not captured",
                }
            except (OSError, subprocess.SubprocessError):
                self.manifest["code"] = {"commit": None}
            try:
                untracked = (
                    subprocess.check_output(
                        [
                            "git",
                            "ls-files",
                            "--others",
                            "--exclude-standard",
                            "--",
                            "openrsi",
                            "environment",
                            "pyproject.toml",
                        ],
                        cwd=project,
                        stderr=subprocess.DEVNULL,
                    )
                    .decode()
                    .splitlines()
                )
                self.manifest["code"]["untracked_sources"] = {
                    name: self.bytes(
                        redact((project / name).read_text()).encode(), ".txt", group="code"
                    )
                    for name in untracked
                    if (project / name).suffix in {".py", ".yaml", ".json", ".sh", ".toml", ".md"}
                }
                self.manifest["code"]["scope"] = "tracked diff and untracked source files"
            except (OSError, subprocess.SubprocessError):
                pass
            atomic_json(manifest, self.manifest)
            import yaml

            (self.root / "config.yaml").write_text(
                yaml.safe_dump(
                    self.encode(redact(config or {}), external=False),
                    allow_unicode=True,
                    sort_keys=False,
                )
            )
            self.finish("running")

    @contextmanager
    def locked(self):
        with self._lock, (self.root / ".recording.lock").open("a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def bytes(self, value, suffix, *, group=None):
        from openrsi.runtime.recording_artifacts import write_artifact

        return write_artifact(self.root, value, suffix, atomic_json, group=group)

    def encode(self, value, *, external=True):
        value = redact(value)
        if isinstance(value, np.ndarray):
            if not external:
                return value.tolist()
            import io

            stream = io.BytesIO()
            png = value.dtype == np.uint8 and value.ndim == 3 and value.shape[-1] in (3, 4)
            if png:
                from PIL import Image

                Image.fromarray(value).save(stream, format="PNG")
            else:
                np.save(stream, value, allow_pickle=False)
            return {
                **self.bytes(stream.getvalue(), ".png" if png else ".npy"),
                "encoding": "ndarray",
                "shape": list(value.shape),
                "dtype": value.dtype.str,
            }
        if isinstance(value, dict):
            return {str(k): self.encode(v, external=external) for k, v in value.items()}
        if isinstance(value, (tuple, list)):
            return [self.encode(v, external=external) for v in value]
        if isinstance(value, bytes):
            return {**self.bytes(value, ".bin"), "encoding": "bytes"}
        if isinstance(value, str) and external:
            image = decode_base64_image(value)
            if image is not None:
                decoded, suffix = image
                return {**self.bytes(decoded, suffix), "encoding": "base64"}
            if value.startswith("data:") and ";base64," in value:
                header, body = value.split(",", 1)
                return {
                    **self.bytes(base64.b64decode(body, validate=True), ".bin"),
                    "encoding": "data_url",
                    "header": header,
                }
            if len(value) < 4096 and "\n" not in value:
                try:
                    path = Path(value)
                    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".npy"} and path.is_file():
                        return {
                            **self.bytes(path.read_bytes(), path.suffix),
                            "encoding": "file",
                            "original_name": path.name,
                        }
                except OSError:
                    pass
        if value is None or isinstance(value, (str, int, bool)):
            return value
        if isinstance(value, float):
            return value if math.isfinite(value) else {"nonfinite": str(value)}
        raise TypeError(f"Unsupported experiment value: {type(value).__name__}")

    def blob(self, value):
        """Encode inline public evidence; only binary attachments become files."""
        return self.encode(value)

    def episode(self, episode_id="episode_000", *, metadata=None):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", episode_id) or episode_id in {".", ".."}:
            raise ValueError("Invalid episode identifier")
        directory = self.root / "episodes" / episode_id
        directory.mkdir(parents=True, exist_ok=True)
        with self.locked():
            manifest = json.loads((self.root / "manifest.json").read_text())
            if episode_id not in manifest["episodes"]:
                manifest["episodes"].append(episode_id)
                atomic_json(self.root / "manifest.json", manifest)
        episode = EpisodeRecorder(self, episode_id)
        if not (directory / "result.json").exists():
            episode.finish("running")
            episode.event("runtime", "episode.started", data={"metadata": metadata or {}})
        return episode

    def finish(self, reason, *, metrics=None):
        episodes = []
        for path in sorted((self.root / "episodes").glob("*/result.json")):
            episodes.append(json.loads(path.read_text()))
        successes = [r["task"]["success"] for r in episodes]
        success = (
            True
            if True in successes
            else False
            if successes and all(v is False for v in successes)
            else None
        )
        value = {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.manifest["run_id"],
            "execution": {"status": execution_status(reason), "reason": reason},
            "task": {"success": success, "source": "episode_results", "aggregation": "any_success"},
            "metrics": metrics if metrics is not None else self.aggregate_metrics(episodes),
            "episodes": [r["episode_id"] for r in episodes],
            "updated_at": now(),
        }
        atomic_json(self.root / "result.json", value)
        return value

    @staticmethod
    def aggregate_metrics(episodes):
        totals = {}
        for episode in episodes:
            for key, value in episode.get("metrics", {}).items():
                if type(value) in (int, float):
                    totals[key] = totals.get(key, 0) + value
        totals["episodes"] = len(episodes)
        totals["scored_episodes"] = sum(type(r["task"]["success"]) is bool for r in episodes)
        totals["successful_episodes"] = sum(r["task"]["success"] is True for r in episodes)
        return totals

    def workspace(self, episode_id):
        with self._lock:
            return self._workspace(episode_id)

    def _workspace(self, episode_id):
        if self.mode == "debug":
            root = self.root / "debug"
        else:
            if self._temporary is None:
                self._temporary = tempfile.TemporaryDirectory(prefix="openrsi-recording-")
            root = Path(self._temporary.name)
        path = root / episode_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._temporary is not None:
            self._preserve_diagnostic_logs(Path(self._temporary.name))
            self._temporary.cleanup()
            self._temporary = None
        if not (self.root / "manifest.json").is_file():
            return  # A temporary caller-owned experiment may already be removed.
        manifest = json.loads((self.root / "manifest.json").read_text())
        result = json.loads((self.root / "result.json").read_text())
        if self._owns_recording and result["execution"]["status"] not in {"running", "not_started"}:
            try:
                from openrsi.runtime.media import finalize_media

                finalize_media(self.root)
            except Exception as exc:
                manifest = json.loads((self.root / "manifest.json").read_text())
                manifest["recording"]["media_export"] = {"status": "error", "reason": redact(str(exc))}
                atomic_json(self.root / "manifest.json", manifest)
                warnings.warn(f"Robot preview unavailable: {redact(str(exc))}", RuntimeWarning, stacklevel=2)
            manifest = json.loads((self.root / "manifest.json").read_text())
            self.manifest = manifest
        if (
            self._owns_recording
            and self.mode != "debug"
            and manifest["recording"].get("target") in {"training", "both"}
            and manifest["recording"].get("primary") not in {"training-v1", "dual-v1"}
            and result["execution"]["status"] not in {"running", "not_started"}
        ):
            try:
                from openrsi.runtime.datasets.recording import finalize_with_runtime

                finalize_with_runtime(self.root)
                self.manifest = json.loads((self.root / "manifest.json").read_text())
            except Exception as exc:
                # Preserve the durable journal when a dependency or schema is
                # unsupported. Never mislabel it as a finalized training dataset.
                manifest = json.loads((self.root / "manifest.json").read_text())
                manifest["recording"]["finalization_error"] = redact(str(exc))
                atomic_json(self.root / "manifest.json", manifest)
                warnings.warn(
                    f"Training data not finalized; journal retained: {redact(str(exc)).strip().splitlines()[-1]}",
                    RuntimeWarning,
                    stacklevel=2,
                )

    def _preserve_diagnostic_logs(self, workspace):
        """Keep process diagnostics for unfinished/failed runs, not inference caches."""
        result = json.loads((self.root / "result.json").read_text())
        for directory in workspace.iterdir():
            if not directory.is_dir() or directory.is_symlink():
                continue
            result_path = self.root / "episodes" / directory.name / "result.json"
            episode = json.loads(result_path.read_text()) if result_path.exists() else result
            if result["execution"]["status"] in {"completed", "budget_exhausted"} and episode[
                "execution"
            ]["status"] in {"completed", "budget_exhausted"}:
                continue
            # Each worker owns a workspace; preserve duplicate log names separately.
            target = self.root / "diagnostics" / directory.name / workspace.name
            for source in directory.rglob("*.log"):
                if source.is_symlink() or not source.is_file():
                    continue
                if any(p.is_symlink() for p in source.parents if p.is_relative_to(directory)):
                    continue
                destination = target / source.relative_to(directory)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(redact(source.read_text(errors="replace")), encoding="utf-8")


class EpisodeRecorder:
    def __init__(self, experiment, episode_id):
        self.experiment, self.episode_id = experiment, episode_id
        self.directory = experiment.root / "episodes" / episode_id

    @property
    def workspace(self):
        return self.experiment.workspace(self.episode_id)

    def event(
        self,
        category,
        event,
        *,
        role=None,
        operation_id=None,
        parent_operation_id=None,
        links=None,
        data=None,
    ):
        if category not in CATEGORIES:
            raise ValueError(f"Invalid event category: {category}")
        encoded = self.experiment.encode(data or {})
        with self.experiment.locked():
            current_manifest = json.loads((self.experiment.root / "manifest.json").read_text())
            if current_manifest["recording"].get("primary") in {"training-v1", "dual-v1"}:
                raise ValueError("Training dataset is finalized; start a new experiment")
            state_path = self.experiment.root / ".recording-sequence"
            sequence = int(state_path.read_text()) + 1 if state_path.exists() else 1
            atomic_json(state_path, sequence)
            record = ExperimentEvent(
                self.experiment.manifest["run_id"],
                self.episode_id,
                f"evt_{sequence:09d}",
                sequence,
                now(),
                category,
                event,
                role,
                operation_id or current_operation(),
                parent_operation_id,
                self.experiment.encode(links or {}),
                encoded,
            )
            row = asdict(record)
            if self.experiment.manifest["recording"].get("storage") == LAYOUT:
                write_interaction(self.directory, row, atomic_json)
            else:
                # An explicitly attached historical run retains its original layout.
                # It receives no formatted or dialogue mirrors.
                path = self.directory / f"{category}.jsonl"
                with path.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        return record.event_id

    @contextmanager
    def scope(self, operation_id=None, role=None):
        with recording_scope(self, operation_id, role):
            yield

    def call(
        self,
        category,
        operation,
        function,
        payload=None,
        *,
        role=None,
        metadata=None,
        operation_id=None,
        output_transform=None,
    ):
        identifier = operation_id or uuid4().hex
        parent = current_operation()
        common = dict(role=role, operation_id=identifier, parent_operation_id=parent)
        start = time.monotonic()
        self.event(
            category,
            "call.started",
            **common,
            data={
                "operation": operation,
                "input_ref": self.experiment.blob(payload),
                **(metadata or {}),
            },
        )
        with self.scope(identifier, role):
            try:
                result = function()
            except BaseException as exc:
                self.event(
                    category,
                    "call.failed",
                    **common,
                    data={
                        "operation": operation,
                        "error_type": type(exc).__name__,
                        "duration_ms": (time.monotonic() - start) * 1000,
                    },
                )
                raise
            self.event(
                category,
                "call.completed",
                **common,
                data={
                    "operation": operation,
                    "output_ref": self.experiment.blob(
                        output_transform(result) if output_transform else result
                    ),
                    "duration_ms": (time.monotonic() - start) * 1000,
                },
            )
            return result

    def metrics(self):
        totals = {}
        rows = read_episode_events(
            self.directory, storage=self.experiment.manifest["recording"].get("storage")
        )
        for category in CATEGORIES:
            records = [row for row in rows if row["category"] == category]
            totals[f"{category}_calls"] = sum(r["event"] == "call.started" for r in records)
            totals[f"{category}_failed_calls"] = sum(r["event"] == "call.failed" for r in records)
        totals.update(usage_metrics(rows))
        return totals

    def finish(self, reason, *, verdict=None, source=None, metrics=None):
        value = {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.experiment.manifest["run_id"],
            "episode_id": self.episode_id,
            "execution": {"status": execution_status(reason), "reason": reason},
            "task": self.experiment.encode(task_result(verdict, source)),
            "metrics": self.experiment.encode(
                {
                    **self.metrics(),
                    **(
                        {
                            "control_steps": (
                                asdict(verdict) if is_dataclass(verdict) else verdict
                            ).get("steps")
                        }
                        if verdict is not None
                        and "steps" in (asdict(verdict) if is_dataclass(verdict) else verdict)
                        else {}
                    ),
                    **(metrics or {}),
                }
            ),
            "updated_at": now(),
        }
        with self.experiment.locked():
            if (
                reason != "running"
                and self.experiment.manifest["recording"].get("storage") == LAYOUT
            ):
                for path in interaction_paths(self.directory):
                    document = json.loads(path.read_text(encoding="utf-8"))
                    if document["status"] == "running":
                        document["status"] = (
                            "interrupted"
                            if execution_status(reason) == "interrupted"
                            else "incomplete"
                        )
                        atomic_json(path, document)
            atomic_json(self.directory / "result.json", value)
        return value


def collect_native_video(episode, source):
    """Copy a finalized native preview; never invent a frame/control-step mapping."""
    import shutil

    source = Path(source).resolve()
    videos = [
        p
        for p in sorted(source.rglob("*.mp4"))
        if ".tmp." not in p.name and not p.is_relative_to(episode.experiment.root / "media")
    ]
    if not videos:
        return
    selected = next((p for p in videos if "cam_head" in p.name), videos[0])
    directory = episode.experiment.root / "media" / episode.episode_id
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "native-preview.mp4"
    shutil.copyfile(selected, target)
    atomic_json(
        directory / "frames.json",
        {
            "timebase": "native_video",
            "control_step_mapping": None,
            "reason": "native_writer_did_not_export_frame_step_mapping",
        },
    )
    episode.event(
        "runtime",
        "media.created",
        data={
            "video": target.relative_to(episode.experiment.root).as_posix(),
            "source_name": selected.name,
            "frame_mapping_available": False,
        },
    )
