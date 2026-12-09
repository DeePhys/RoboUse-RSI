from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from pathlib import Path

from robouse_rsi.core.recording import CATEGORIES, SCHEMA_VERSION
from robouse_rsi.core.recording.format import is_interaction_layout
from robouse_rsi.evaluation.records.dataset_paths import dataset_directory

MAX_LINE = 8 * 1024 * 1024
MAX_JSON = 4 * 1024 * 1024
MAX_BATCH_EVENTS = 600
MAX_BATCH_BYTES = 8 * 1024 * 1024
_SKIP = {"artifacts", "media", "products", "debug", "episodes", "node_modules", "__pycache__"}


def contained(root, relative):
    root = Path(root).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Path leaves the selected directory")
    return path


def read_json(path, default=None):
    try:
        with Path(path).open("rb") as stream:
            data = stream.read(MAX_JSON + 1)
    except FileNotFoundError:
        return default
    if len(data) > MAX_JSON:
        raise ValueError("Metadata exceeds the display limit")
    return json.loads(data)


class LiveExperiments:
    def __init__(self, root):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError("Experiment directory does not exist")

    def run(self, key):
        path = contained(self.root, key)
        manifest = read_json(contained(path, "manifest.json"))
        if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("Select an experiment with a supported manifest.json")
        experiment = manifest.get("experiment")
        if (
            not isinstance(experiment, dict)
            or not isinstance(experiment.get("name"), str)
            or manifest.get("name") != experiment["name"]
            or not isinstance(manifest.get("run_label"), str)
            or not manifest["run_label"]
        ):
            raise ValueError("Experiment requires current naming metadata")
        return path, manifest

    def discover(self):
        runs, errors = [], []
        for directory, children, files in os.walk(self.root, followlinks=False):
            path = Path(directory)
            depth = len(path.relative_to(self.root).parts)
            children[:] = sorted(
                name
                for name in children
                if name not in _SKIP
                and not name.startswith(".")
                and not (path / name).is_symlink()
                and depth < 6
            )
            if "manifest.json" not in files:
                continue
            key = path.relative_to(self.root).as_posix()
            try:
                metadata = read_json(contained(path, "manifest.json"))
                if (
                    not isinstance(metadata, dict)
                    or "schema_version" not in metadata
                    or "run_id" not in metadata
                    or "experiment" not in metadata
                    or "run_label" not in metadata
                ):
                    continue  # Other tools also use manifest.json for non-experiment files.
                run, manifest = self.run(key)
                episode_results = {}
                for ep_id in manifest.get("episodes", []):
                    if (
                        isinstance(ep_id, str)
                        and re.fullmatch(r"[A-Za-z0-9_.-]+", ep_id)
                        and ep_id not in {".", ".."}
                    ):
                        try:
                            ep_result = read_json(contained(run, f"episodes/{ep_id}/result.json"))
                        except (OSError, ValueError) as exc:
                            errors.append({"run": key, "episode": ep_id, "error": str(exc)})
                            continue
                        if isinstance(ep_result, dict):
                            episode_results[ep_id] = ep_result
                runs.append(
                    {
                        "key": key,
                        "manifest": manifest,
                        "result": read_json(contained(run, "result.json"), {}),
                        "episodes": episode_results,
                    }
                )
            except (OSError, ValueError) as exc:
                errors.append({"run": key, "error": str(exc)})
        runs.sort(key=lambda r: r["manifest"].get("created_at", ""), reverse=True)
        return {"runs": runs, "errors": errors, "root": str(self.root)}

    def snapshot(self, key, episode=None, cursor=None, limit=150):
        root, manifest = self.run(key)
        identifiers = manifest.get("episodes", [])
        if episode and episode not in identifiers:
            raise ValueError("Unknown episode")
        selected = [episode] if episode else identifiers
        for identifier in identifiers:
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", identifier) or identifier in {".", ".."}:
                raise ValueError("Invalid episode identifier")
        if is_interaction_layout(manifest):
            from robouse_rsi.evaluation.records.live_interactions import snapshot

            return snapshot(root, manifest, selected, cursor, limit)
        state = {}
        if cursor:
            try:
                state = json.loads(base64.urlsafe_b64decode(cursor))
                if not isinstance(state, dict):
                    raise ValueError()
            except (ValueError, TypeError) as exc:
                raise ValueError("Invalid stream cursor") from exc
        rows = []
        source_by_id = {}
        offsets = {}
        counts = dict.fromkeys(sorted(CATEGORIES), 0)
        errors = []
        resets = []
        more = False
        bytes_read = 0
        for identifier in selected:
            for category in sorted(CATEGORIES):
                name = f"episodes/{identifier}/{category}.jsonl"
                path = contained(root, name)
                if not path.exists():
                    continue
                try:
                    with path.open("rb") as stream:
                        stat = os.fstat(stream.fileno())
                        previous = state.get(name, {})
                        if not isinstance(previous, dict):
                            raise ValueError("Invalid stream cursor")
                        offset = previous.get("offset", 0)
                        count = previous.get("count", 0)
                        if (
                            type(offset) is not int
                            or type(count) is not int
                            or min(offset, count) < 0
                        ):
                            raise ValueError("Invalid stream cursor")
                        if previous and (
                            previous.get("inode") != stat.st_ino or offset > stat.st_size
                        ):
                            offset, count = 0, 0
                            resets.append({"episode_id": identifier, "category": category})
                        stream.seek(offset)
                        available = min(limit, max(0, MAX_BATCH_EVENTS - len(rows)))
                        if bytes_read >= MAX_BATCH_BYTES:
                            available = 0
                        for _ in range(available):
                            start = stream.tell()
                            line = stream.readline(MAX_LINE + 1)
                            if not line:
                                break
                            if len(line) > MAX_LINE:
                                errors.append(
                                    {
                                        "stream": name,
                                        "offset": start,
                                        "error": "Event exceeds 8 MiB display limit",
                                    }
                                )
                                stream.seek(start)
                                break
                            if bytes_read + len(line) > MAX_BATCH_BYTES and rows:
                                stream.seek(start)
                                more = True
                                break
                            bytes_read += len(line)
                            if not line.endswith(b"\n"):
                                stream.seek(start)  # Resume exactly here after the writer finishes.
                                break
                            try:
                                row = json.loads(line)
                                if (
                                    not isinstance(row, dict)
                                    or row.get("category") != category
                                    or row.get("episode_id") != identifier
                                ):
                                    raise ValueError("Event category or episode mismatch")
                                if (
                                    row.get("schema_version") != SCHEMA_VERSION
                                    or type(row.get("sequence")) is not int
                                    or not isinstance(row.get("event"), str)
                                    or not isinstance(row.get("event_id"), str)
                                    or not isinstance(row.get("timestamp"), str)
                                    or not isinstance(row.get("data"), dict)
                                ):
                                    raise ValueError("Unsupported event record")
                                rows.append(row)
                                source_by_id[row["event_id"]] = name
                                count += 1
                            except (ValueError, UnicodeError) as exc:
                                errors.append({"stream": name, "offset": start, "error": str(exc)})
                        else:
                            more |= stream.tell() < stat.st_size
                        offsets[name] = {
                            "offset": stream.tell(),
                            "inode": stat.st_ino,
                            "count": count,
                        }
                        counts[category] += count
                except FileNotFoundError:
                    continue  # A live directory may be removed between stat and open.
        rows.sort(key=lambda row: row["sequence"])
        episodes = [
            read_json(contained(root, f"episodes/{i}/result.json"), {"episode_id": i})
            for i in identifiers
        ]
        return {
            "manifest": manifest,
            "result": read_json(contained(root, "result.json"), {}),
            "episodes": episodes,
            "events": rows,
            "event_sources": {
                row["event_id"]: source_by_id[row["event_id"]]
                for row in rows
                if row["event_id"] in source_by_id
            },
            "run_dir": str(root),
            "counts": counts,
            "more": more,
            "errors": errors,
            "resets": resets,
            "cursor": base64.urlsafe_b64encode(json.dumps(offsets).encode()).decode(),
        }

    def _dataset_media(self, root, manifest):
        """Expose only videos from declared robot segments in this run's dataset."""
        dataset = dataset_directory(root)
        for episode_id, episode in manifest.get("datasets", {}).items():
            for segment in episode.get("robot", []):
                relative = Path(segment["path"]) / "videos"
                directory = contained(dataset, relative)
                if not directory.is_relative_to(dataset / "robot"):
                    raise ValueError("Robot video leaves its dataset directory")
                for path in sorted(directory.rglob("*")):
                    if path.suffix.lower() not in {".mp4", ".webm"} or not path.is_file():
                        continue
                    resolved = contained(directory, path.relative_to(directory))
                    yield (
                        {
                            "path": "datasets/" + path.relative_to(dataset).as_posix(),
                            "bytes": resolved.stat().st_size,
                            "episode": episode_id,
                        },
                        resolved,
                    )

    def media(self, key):
        root, manifest = self.run(key)
        directory = contained(root, "media")
        files = []
        if directory.exists():
            for path in sorted(directory.rglob("*")):
                if path.suffix.lower() in {".mp4", ".webm"} and path.is_file():
                    contained(root, path.relative_to(root))
                    files.append(
                        {"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size}
                    )
        previews = {}
        for episode in manifest.get("episodes", []):
            relative = f"media/{episode}/trajectory.mp4"
            if contained(root, relative).is_file():
                previews[episode] = relative
        selected = []
        for item in files:
            relative = Path(item["path"])
            episode = relative.parts[1] if len(relative.parts) > 2 else None
            if episode in previews and item["path"] != previews[episode]:
                continue
            details = manifest.get("media", {}).get(episode, {})
            metadata = {"episode": episode} if episode is not None else {}
            if details.get("cameras"):
                metadata["cameras"] = details["cameras"]
            frames = details.get("frames")
            if isinstance(frames, str) and frames.startswith("media/"):
                frame_path = contained(root, frames)
                if frame_path.is_relative_to(directory) and frame_path.is_file():
                    metadata["frame_map"] = frames
            selected.append({**item, **metadata})
        for item, _ in self._dataset_media(root, manifest):
            # Independent camera streams remain the training source. A shared
            # benchmark preview is the default presentation for that episode.
            parts = Path(item["path"]).parts
            if len(parts) > 2 and parts[2] in previews:
                continue
            selected.append(item)
        return selected

    def attachment(self, key, name):
        root, manifest = self.run(key)
        relative = Path(name)
        if relative.parts and relative.parts[0] == "datasets":
            for item, path in self._dataset_media(root, manifest):
                if name == item["path"]:
                    return path
            raise ValueError("Only declared robot videos are available from datasets")
        if not relative.parts or relative.parts[0] not in {"artifacts", "media"}:
            raise ValueError("Only experiment artifacts and media are available")
        path = contained(root, relative)
        if not path.is_relative_to(root / relative.parts[0]):
            raise ValueError("Attachment leaves its artifact or media directory")
        if path.suffix.lower() not in {
            ".json",
            ".txt",
            ".png",
            ".jpg",
            ".jpeg",
            ".webp",
            ".bin",
            ".npy",
            ".mp4",
            ".webm",
        }:
            raise ValueError("Unsupported attachment type")
        if not path.is_file():
            raise FileNotFoundError("Attachment not found")
        return path


def llm_window(store, key, episode=None, cursor=None):
    """Read a bounded recent LLM window; do not mistake partial lines for events."""

    root, manifest = store.run(key)
    identifiers = manifest.get("episodes", [])
    if episode and episode not in identifiers:
        raise ValueError("Unknown episode")
    if is_interaction_layout(manifest):
        from robouse_rsi.evaluation.records.live_interactions import (
            llm_window as interaction_window,
        )

        result_path = (
            contained(root, f"episodes/{episode}/result.json") if episode else root / "result.json"
        )
        return interaction_window(
            root, [episode] if episode else identifiers, read_json(result_path, {}), cursor
        )
    files = []
    signature = []
    for identifier in [episode] if episode else identifiers:
        path = contained(root, f"episodes/{identifier}/llm.jsonl")
        if path.exists():
            stat = path.stat()
            files.append((stat.st_mtime_ns, identifier, path, stat.st_size))
            signature.append((identifier, stat.st_ino, stat.st_size, stat.st_mtime_ns))
    result_path = (
        contained(root, f"episodes/{episode}/result.json") if episode else root / "result.json"
    )
    result = read_json(result_path, {})
    token = hashlib.sha256(
        json.dumps([signature, result.get("execution")], sort_keys=True).encode()
    ).hexdigest()
    if cursor == token:
        return {"cursor": token, "unchanged": True}
    rows = []
    errors = []
    budget = MAX_BATCH_BYTES
    truncated = False
    for _, identifier, path, size in sorted(files, reverse=True):
        if not budget or len(rows) >= MAX_BATCH_EVENTS:
            truncated = True
            break
        length = min(size, budget)
        with path.open("rb") as stream:
            stream.seek(size - length)
            raw = stream.read(length)
        budget -= len(raw)
        if length < size:
            raw = raw.partition(b"\n")[2]
            truncated = True
        lines = raw.split(b"\n")[:-1]  # A partially appended event is not a complete event.
        remaining = MAX_BATCH_EVENTS - len(rows)
        truncated |= len(lines) > remaining
        for line in lines[-remaining:]:
            try:
                row = json.loads(line)
                if row.get("category") != "llm" or row.get("episode_id") != identifier:
                    raise ValueError("Invalid LLM event scope")
                if not isinstance(row.get("data"), dict) or type(row.get("sequence")) is not int:
                    raise ValueError("Invalid LLM event")
                rows.append(row)
            except (ValueError, AttributeError) as exc:
                errors.append(str(exc))
    return {
        "cursor": token,
        "events": sorted(rows, key=lambda row: row["sequence"]),
        "execution": result.get("execution", {}).get("status"),
        "errors": errors,
        "truncated": truncated,
    }
