"""Publish self-contained training exports into a shared, indexed collection.

Completed contributions are immutable. A collection lock serializes publication
and catalog rebuilds. Logs are detached only after copied files are verified.
"""

import fcntl
import json
import shutil
import tempfile
from copy import deepcopy
from pathlib import Path

from robouse_rsi.config.paths import datasets_root
from robouse_rsi.runtime.datasets.eligibility import (
    execution_skip_reason,
    has_samples,
    mark_skipped,
)
from robouse_rsi.runtime.recording.names import label
from robouse_rsi.utils.hashing import file_sha256
from robouse_rsi.utils.io.json import atomic_json

FORMAT = "robouse-rsi-dataset-collection-v1"


def _read(path):
    return json.loads(path.read_text())


def _file(root, relative):
    path = root / relative
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Dataset file leaves its source")
    return path


def _copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    digest = file_sha256(source)
    if file_sha256(destination) != digest:
        raise ValueError("Dataset copy checksum mismatch")
    return digest


def _verify(directory, document):
    for relative, digest in document["files"].items():
        if file_sha256(_file(directory, relative)) != digest:
            raise ValueError(f"Published dataset is missing or modified: {relative}")


def _catalog(root):
    sources = []
    registry = {}
    robot = []
    robot_instruction = []
    for path in sorted((root / "sources").glob("*/source.json")):
        source = _read(path)
        prefix = path.parent.relative_to(root)
        sources.append(
            {
                "source": path.parent.name,
                "run_id": source["run_id"],
                "experiment": source["experiment"],
                "log_path": source["log_path"],
                "metadata": path.relative_to(root).as_posix(),
                "tasks": {
                    episode: data.get("task") for episode, data in source["datasets"].items()
                },
                "llm_samples": sum(
                    episode_dataset["llm_samples"]
                    for episode_dataset in source["datasets"].values()
                ),
                "robot_frames": sum(
                    robot_segment["frames"]
                    for episode_dataset in source["datasets"].values()
                    for robot_segment in episode_dataset["robot"]
                ),
                "robot_instruction_frames": sum(
                    robot_segment["frames"]
                    for episode_dataset in source["datasets"].values()
                    for robot_segment in episode_dataset.get("robot_instruction", [])
                ),
            }
        )
        for episode, data in source["datasets"].items():
            if data["llm_samples"]:
                registry[data["llm_dataset"]] = {
                    "file_name": (prefix / data["llm_file"]).as_posix(),
                    "formatting": "sharegpt",
                    "columns": {
                        "messages": "conversations",
                        "images": "images",
                        "system": "system",
                        "tools": "tools",
                    },
                }
            for kind, entries in (("robot", robot), ("robot_instruction", robot_instruction)):
                for segment in data.get(kind, []):
                    entry = {
                        **segment,
                        "path": (prefix / segment["path"]).as_posix(),
                        "run_id": source["run_id"],
                        "episode": episode,
                        "task": data.get("task"),
                        "experiment": source["experiment"],
                    }
                    if segment.get("provenance_file"):
                        entry["provenance_file"] = (prefix / segment["provenance_file"]).as_posix()
                    entries.append(entry)
    atomic_json(root / "dataset_info.json", registry)
    atomic_json(
        root / "catalog.json",
        {
            "format": FORMAT,
            "sources": sources,
            "robot": robot,
            "robot_instruction": robot_instruction,
            "training_products": {
                "llm_distillation": {
                    "format": "llamafactory-sharegpt-v1",
                    "registry": "dataset_info.json",
                },
                "robot_task": {"format": "lerobot-v3-video-v1", "index": "robot"},
                "robot_instruction": {
                    "format": "lerobot-v3-video-v1",
                    "index": "robot_instruction",
                },
            },
            "totals": {
                "runs": len(sources),
                "llm_samples": sum(s["llm_samples"] for s in sources),
                "robot_frames": sum(s["robot_frames"] for s in sources),
                "robot_instruction_frames": sum(s["robot_instruction_frames"] for s in sources),
            },
        },
    )
    text = (
        "# Recorded conversations and robot trajectories\n\n"
        "Open `catalog.json` to find tasks, conversation counts, and robot segments by run. "
        "Each shard under `sources/` includes a `source.json` with its origin and checksums. "
        "Images and videos travel with the collection.\n\n"
        "## Read a trajectory\n\n"
        "Pass a segment path from `robot` or `robot_instruction` in the catalog to "
        "`LeRobotDataset` as its root, relative to this directory. The first view uses the "
        "original task instruction. Each instruction-conditioned segment covers consecutive "
        "actions from one planner delegation. Its `instruction.json` records the instruction, "
        "model, call evidence, and subtask outcome when known. Keep action windows within a "
        "segment. The two views may cover the same control steps.\n\n"
        "Failed or interrupted runs can contribute complete chunks. Check the recorded outcome "
        "and truncation flag when selecting episodes. If you split the collection for an "
        "experiment, group both views by their original run ID.\n\n"
        "## Use conversations with LLaMA-Factory\n\n"
        "Select one or more registered names from `dataset_info.json` and set the paths "
        "to this collection in your LLaMA-Factory configuration.\n\n"
        "```yaml\ndataset_dir: /absolute/path/to/collection\nmedia_dir: /absolute/path/to/collection\n"
        f"dataset: {','.join(registry) if registry else '<name from dataset_info.json>'}\n"
        "mask_history: true\ntrain_on_prompt: false\n```\n"
    )
    temporary = root / ".README.tmp"
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(root / "README.md")


def _export(run, stage, source_name, manifest):
    datasets = deepcopy(manifest["datasets"])
    copied = {}
    for episode, data in datasets.items():
        samples = _read(_file(run, data["llm_file"]))
        for sample in samples:
            images = []
            for relative in sample.get("images", []):
                source = _file(run, relative)
                destination = Path("images") / source.name
                # Attachment names are already unique within a run. Detect any
                # custom name collision instead of silently substituting pixels.
                name = destination.as_posix()
                if name not in copied:
                    copied[name] = _copy(source, stage / destination)
                elif copied[name] != file_sha256(source):
                    raise ValueError("Training image names collide within the source")
                images.append((Path("sources") / source_name / destination).as_posix())
            sample["images"] = images
        atomic_json(stage / data["llm_file"], samples)
        _copy(_file(run, data["llm_index"]), stage / data["llm_index"])
        data["llm_dataset"] = f"{source_name}__{episode}"
        if data.get("robot_instruction_index"):
            relative = data["robot_instruction_index"]
            _copy(_file(run, relative), stage / relative)
        for kind in ("robot", "robot_instruction"):
            for segment in data.get(kind, []):
                directory = _file(run, segment["path"])
                for path in directory.rglob("*"):
                    if path.is_symlink():
                        raise ValueError("Exported datasets cannot depend on symlink targets")
                    if path.is_file():
                        _copy(path, stage / path.relative_to(run))
    files = {
        path.relative_to(stage).as_posix(): file_sha256(path)
        for path in stage.rglob("*")
        if path.is_file()
    }
    document = {
        "format": FORMAT,
        "run_id": manifest["run_id"],
        "log_path": str(run),
        "experiment": manifest.get("experiment", {}),
        "created_at": manifest.get("created_at"),
        "code_commit": manifest.get("code", {}).get("commit"),
        "result": _read(run / "result.json"),
        "datasets": datasets,
        "files": files,
    }
    atomic_json(stage / "source.json", document)
    _verify(stage, document)
    return document


def publish_collection(run, destination=None):
    run = Path(run).resolve()
    with (run / ".recording.lock").open("a+") as run_lock:
        fcntl.flock(run_lock, fcntl.LOCK_EX)
        manifest = _read(run / "manifest.json")
        reason = execution_skip_reason(_read(run / "result.json"), run)
        if reason:
            return mark_skipped(run, manifest, reason)
        if manifest.get("recording", {}).get("primary") not in {"dual-v1", "training-v1"}:
            raise ValueError("Finalize the dataset before publication")
        if not any(has_samples(data) for data in manifest.get("datasets", {}).values()):
            return mark_skipped(run, manifest, "no_training_samples")
        existing = manifest.get("dataset_store")
        root = datasets_root(
            destination or (existing or {}).get("root") or manifest["recording"].get("dataset_root")
        )
        if existing and root != Path(existing["root"]):
            raise ValueError("This run is already published; move the whole collection explicitly")
        if root.is_relative_to(run) or run.is_relative_to(root):
            raise ValueError("Training collection must be separate from experiment logs")
        root.mkdir(parents=True, exist_ok=True)
        with (root / ".collection.lock").open("a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            (root / "sources").mkdir(exist_ok=True)
            matches = [
                p
                for p in (root / "sources").glob("*/source.json")
                if _read(p)["run_id"] == manifest["run_id"]
            ]
            if len(matches) > 1:
                raise ValueError("Duplicate run identity in dataset collection")
            if matches:
                directory = matches[0].parent
                document = _read(matches[0])
                _verify(directory, document)
            elif existing:
                raise ValueError("Published dataset is missing; original logs retained")
            else:
                stem = label(manifest.get("name", "experiment")) + "--" + label(run.name)
                name, number = stem, 2
                while (root / "sources" / name).exists():
                    name = f"{stem}-{number:03d}"
                    number += 1
                directory = root / "sources" / name
                with tempfile.TemporaryDirectory(prefix=".export-", dir=root) as temporary:
                    stage = Path(temporary) / "source"
                    stage.mkdir()
                    document = _export(run, stage, name, manifest)
                    stage.rename(directory)
            _catalog(root)
            manifest["dataset_store"] = {
                "format": FORMAT,
                "root": str(root),
                "source": directory.name,
            }
            manifest["datasets"] = document["datasets"]
            manifest["recording"].pop("finalization_error", None)
            atomic_json(run / "manifest.json", manifest)
            # Publication is complete. A crash during cleanup is safe to retry.
            for name in ("llm", "robot", "robot_instruction"):
                path = run / name
                if path.exists():
                    shutil.rmtree(path)
        return manifest["datasets"]
