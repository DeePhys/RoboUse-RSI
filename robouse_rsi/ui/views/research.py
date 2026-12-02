"""Bounded, read-only campaign projections for the versioned research workspace."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from robouse_rsi.config.experiment import experiment_identity
from robouse_rsi.core.recording import SCHEMA_VERSION

MAX_JSON = 4 * 1024 * 1024
MAX_DIRECTORIES = 4096
MAX_CAMPAIGNS = 100
MAX_TRIALS = 500
MAX_FILES = 200
MAX_PUBLICATIONS = 20
MAX_PREVIEW = 64 * 1024
MAX_KNOWLEDGE_BYTES = 8 * 1024 * 1024
_SKIP = {"artifacts", "media", "products", "debug", "episodes", "node_modules", "__pycache__"}


def confined(root, relative):
    """Reject traversal and symlinks, including links that happen to remain inside root."""
    if not isinstance(relative, str) or "\x00" in relative:
        raise ValueError("Invalid campaign path")
    relative = Path(relative)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Campaign path must stay inside the selected directory")
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("Campaign symlinks are not supported")
    if not path.resolve().is_relative_to(root):
        raise ValueError("Campaign path leaves the selected directory")
    return path


def document(path, default=None):
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_JSON + 1)
    except FileNotFoundError:
        return default
    if len(data) > MAX_JSON:
        raise ValueError("Campaign metadata exceeds the display limit")
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError("Campaign metadata must be an object")
    return value


def mapping(value):
    return value if isinstance(value, dict) else {}


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


class ResearchCampaigns:
    """Only recorded campaign reports declare campaign membership and frozen knowledge."""

    def __init__(self, root):
        self.root = Path(root).resolve()

    def load(self, key):
        directory = confined(self.root, key)
        report = document(confined(directory, "campaign.json"))
        if not report:
            raise FileNotFoundError("Campaign report not found")
        if not isinstance(report.get("status"), str) or not all(
            isinstance(report.get(field, []), list) for field in ("trials", "publications")
        ):
            raise ValueError("Unsupported campaign report")
        config = document(confined(directory, "campaign-config.json"), {})
        if not isinstance(config.get("stages", []), list):
            raise ValueError("Campaign stages must be a list")
        return directory, report, config

    @staticmethod
    def stages(config):
        stages = []
        for stage in config.get("stages", [])[:MAX_TRIALS]:
            if not isinstance(stage, dict) or not isinstance(stage.get("name"), str):
                continue
            projected = {"name": stage["name"]}
            if isinstance(stage.get("freeze"), str):
                projected["freeze"] = stage["freeze"]
            else:
                for field in ("executor", "attempts", "stop_on_success"):
                    if field in stage:
                        projected[field] = stage[field]
                if isinstance(stage.get("knowledge"), dict):
                    projected["knowledge"] = {
                        k: v for k, v in stage["knowledge"].items() if k in {"name", "access"}
                    }
                try:
                    identity = experiment_identity(mapping(stage.get("config")))
                except (ValueError, TypeError, AttributeError):
                    identity = mapping(mapping(stage.get("config")).get("experiment"))
                projected.update(
                    {
                        k: identity[k]
                        for k in ("method", "benchmark", "task", "seed")
                        if k in identity
                    }
                )
            stages.append(projected)
        return stages

    def summary(self, key, directory, report, config):
        stages = self.stages(config)
        return {
            "key": key,
            "name": mapping(config.get("experiment")).get("name") or directory.name,
            "status": report["status"],
            "methods": sorted({s["method"] for s in stages if isinstance(s.get("method"), str)}),
            "benchmarks": sorted(
                {s["benchmark"] for s in stages if isinstance(s.get("benchmark"), str)}
            ),
            "trial_count": len(report.get("trials", [])),
            "publication_count": len(report.get("publications", [])),
            "updated_at": datetime.fromtimestamp(
                (directory / "campaign.json").stat().st_mtime, timezone.utc
            ).isoformat(),
            "active": {
                k: v for k, v in mapping(report.get("active")).items() if k in {"stage", "attempt"}
            }
            or None,
        }

    def discover(self):
        campaigns = []
        errors = []
        visited = 0
        truncated = False
        for directory, children, files in os.walk(self.root, followlinks=False):
            visited += 1
            if visited > MAX_DIRECTORIES or len(campaigns) >= MAX_CAMPAIGNS:
                truncated = True
                break
            path = Path(directory)
            depth = len(path.relative_to(self.root).parts)
            children[:] = sorted(
                name
                for name in children
                if depth < 6
                and name not in _SKIP
                and not name.startswith(".")
                and not (path / name).is_symlink()
            )
            if "campaign.json" not in files:
                continue
            children[:] = [name for name in children if name not in {"trials", "knowledge"}]
            key = path.relative_to(self.root).as_posix()
            try:
                selected, report, config = self.load(key)
                campaigns.append(self.summary(key, selected, report, config))
            except (OSError, ValueError, TypeError) as exc:
                errors.append({"campaign": key, "error": str(exc)})
        campaigns.sort(key=lambda row: row["updated_at"], reverse=True)
        return {
            "campaigns": campaigns,
            "errors": errors,
            "root": str(self.root),
            "truncated": truncated,
        }

    def recorded_path(self, directory, value):
        if not isinstance(value, str) or ".." in Path(value).parts:
            raise ValueError("Invalid recorded trial directory")
        path = Path(value)
        if path.is_absolute():
            try:
                value = path.relative_to(directory).as_posix()
            except ValueError as exc:
                raise ValueError("Recorded trial leaves its campaign") from exc
        return confined(directory, value)

    def trial(self, directory, row, stages, *, active=False):
        if (
            not isinstance(row.get("stage"), str)
            or type(row.get("attempt")) is not int
            or row["attempt"] < 0
        ):
            raise ValueError("Trial requires a stage name and nonnegative attempt")
        stage = stages.get(row.get("stage"), {})
        access = mapping(stage.get("knowledge")).get("access")
        result = {
            "key": f"{row.get('stage', 'trial')}:{row.get('attempt', 0)}",
            "stage": row.get("stage"),
            "attempt": row.get("attempt"),
            "phase": {"write": "playground", "read": "test"}.get(access, "trial"),
            "status": "running" if active else row.get("status", "completed"),
            "success": row.get("success") if type(row.get("success")) is bool else None,
            "active": active,
            "run": None,
            "url": None,
            **{k: stage[k] for k in ("method", "benchmark", "task", "seed") if k in stage},
        }
        payload = mapping(row.get("result"))
        result["result"] = {
            k: payload[k] for k in ("benchmark", "metrics", "error", "error_type") if k in payload
        }
        if isinstance(row.get("directory"), str):
            path = self.recorded_path(directory, row["directory"])
            manifest = document(confined(path, "manifest.json"), {})
            if manifest.get("schema_version") == SCHEMA_VERSION and isinstance(
                manifest.get("experiment"), dict
            ):
                result["run"] = path.relative_to(self.root).as_posix()
                result["url"] = "/?" + urlencode({"run": result["run"]})
                identity = manifest["experiment"]
                result.update(
                    {
                        k: identity[k]
                        for k in ("method", "benchmark", "task", "seed")
                        if k in identity
                    }
                )
                metadata = mapping(manifest.get("metadata"))
                if "layout" in metadata:
                    result["layout"] = metadata["layout"]
                run_result = document(confined(path, "result.json"), {})
                created, updated = (
                    timestamp(manifest.get("created_at")),
                    timestamp(run_result.get("updated_at")),
                )
                result["created_at"] = manifest.get("created_at")
                if created and updated and not active and result["status"] != "running":
                    try:
                        seconds = (updated - created).total_seconds()
                    except TypeError:
                        seconds = -1
                    if math.isfinite(seconds) and seconds >= 0:
                        result["duration_s"] = seconds
        return result

    def publication(self, directory, row, budget):
        name = row.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", name):
            raise ValueError("Invalid knowledge name")
        root = confined(directory, f"knowledge/{name}")
        snapshot = document(confined(root, "snapshot.json"), {})
        result = {
            "name": name,
            "protocol": row.get("protocol"),
            "sha256": row.get("sha256"),
            "files": [],
            "sources": [],
            "frozen": False,
            "integrity": "unavailable",
        }
        sources = row.get("sources", [])
        if not isinstance(sources, list):
            raise ValueError("Publication sources must be a list")
        for source in sources[:MAX_TRIALS]:
            result["sources"].append(
                self.recorded_path(directory, source).relative_to(self.root).as_posix()
            )
        if (
            not snapshot
            or snapshot.get("sha256") != row.get("sha256")
            or snapshot.get("protocol") != row.get("protocol")
        ):
            return result
        if row.get("protocol") == "skills_lessons":
            bundle = document(confined(root, "frozen/knowledge.json"), {})
            files = bundle.get("files")
            if (
                bundle.get("protocol") != "workspace-session-v1"
                or not isinstance(files, dict)
                or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items())
            ):
                return result
            digest = hashlib.sha256(
                json.dumps(files, sort_keys=True, ensure_ascii=True).encode()
            ).hexdigest()
            verified = digest == row.get("sha256") == bundle.get("sha256") and sorted(
                files
            ) == snapshot.get("files")
            for name, text in list(files.items())[:MAX_FILES]:
                if not name.startswith(("skills/", "lessons/")):
                    raise ValueError("Invalid Skills/Lessons artifact name")
                confined(root, "frozen/" + name)
                raw = text.encode()
                result["files"].append(self.preview(name, raw, budget))
            result["integrity"] = "verified" if verified else "mismatch"
            result["frozen"] = verified
            result["truncated"] = len(files) > MAX_FILES
        elif row.get("protocol") == "experience_corpus":
            files = snapshot.get("files")
            if not isinstance(files, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in files.items()
            ):
                return result
            digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
            verified = digest == row.get("sha256")
            checked = 0
            for name, expected in list(files.items())[:MAX_FILES]:
                path = confined(root, "frozen/" + name)
                if not budget["bytes"]:
                    break
                with path.open("rb") as stream:
                    raw = stream.read(min(MAX_JSON, budget["bytes"]) + 1)
                if len(raw) > min(MAX_JSON, budget["bytes"]):
                    budget["bytes"] = max(0, budget["bytes"] - len(raw))
                    result["files"].append(
                        {"path": name, "sha256": expected, "preview_unavailable": True}
                    )
                    verified = False
                    continue
                result["files"].append(self.preview(name, raw, budget))
                verified = verified and hashlib.sha256(raw).hexdigest() == expected
                checked += 1
            verified = verified and checked == len(files)
            result["integrity"] = "verified" if verified else "unverified"
            result["frozen"] = verified
            result["truncated"] = checked < len(files)
        return result

    @staticmethod
    def preview(name, raw, budget):
        budget["bytes"] = max(0, budget["bytes"] - len(raw))
        result = {"path": name, "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}
        allowed = min(MAX_PREVIEW, budget["preview"])
        budget["preview"] -= min(len(raw), allowed)
        try:
            text = raw[:allowed].decode("utf-8")
            if "\x00" in text:
                raise UnicodeError()
            result["content"] = text
            result["truncated"] = len(raw) > allowed
        except UnicodeError:
            result["preview_unavailable"] = True
        return result

    def detail(self, key):
        directory, report, config = self.load(key)
        stages = self.stages(config)
        result = {
            **self.summary(key, directory, report, config),
            "stages": stages,
            "trials": [],
            "publications": [],
            "evaluation": mapping(report.get("evaluation")) or None,
            "errors": [],
            "truncated": (
                len(report.get("trials", [])) > MAX_TRIALS
                or len(report.get("publications", [])) > MAX_PUBLICATIONS
                or len(config.get("stages", [])) > MAX_TRIALS
            ),
        }
        stage_map = {s["name"]: s for s in stages}
        rows = [(row, False) for row in report.get("trials", [])[:MAX_TRIALS]]
        if isinstance(report.get("active"), dict):
            active = report["active"]
            if not any(
                row.get("stage") == active.get("stage")
                and row.get("attempt") == active.get("attempt")
                for row, _ in rows
                if isinstance(row, dict)
            ):
                rows.append((active, True))
        seen = set()
        for row, active in rows:
            try:
                if not isinstance(row, dict):
                    raise ValueError("Invalid trial record")
                trial = self.trial(directory, row, stage_map, active=active)
                if trial["key"] in seen:
                    raise ValueError("Duplicate campaign trial")
                seen.add(trial["key"])
                result["trials"].append(trial)
            except (OSError, ValueError, TypeError) as exc:
                result["errors"].append({"trial": mapping(row).get("stage"), "error": str(exc)})
        budget = {"bytes": MAX_KNOWLEDGE_BYTES, "preview": 512 * 1024}
        for row in report.get("publications", [])[:MAX_PUBLICATIONS]:
            try:
                if not isinstance(row, dict):
                    raise ValueError("Invalid publication record")
                result["publications"].append(self.publication(directory, row, budget))
            except (OSError, ValueError, TypeError) as exc:
                result["errors"].append(
                    {"publication": mapping(row).get("name"), "error": str(exc)}
                )
        return result
