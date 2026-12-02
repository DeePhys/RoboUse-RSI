"""Publish self-contained training exports into a shared, indexed collection.

Completed contributions are immutable. A collection lock serializes publication
and catalog rebuilds. Logs are detached only after copied files are verified.
"""

import fcntl
import hashlib
import json
import shutil
import tempfile
from copy import deepcopy
from pathlib import Path

from robouse_rsi.runtime.datasets.eligibility import (
    execution_skip_reason,
    has_samples,
    mark_skipped,
)
from robouse_rsi.runtime.recording.names import label

FORMAT = "robouse-rsi-dataset-collection-v1"


def _read(path):
    return json.loads(path.read_text())


def _file(root, relative):
    path = root / relative
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Dataset file leaves its source")
    return path


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    digest = _digest(source)
    if _digest(destination) != digest:
        raise ValueError("Dataset copy checksum mismatch")
    return digest


def _verify(directory, document):
    for relative, digest in document["files"].items():
        if _digest(_file(directory, relative)) != digest:
            raise ValueError(f"Published dataset is missing or modified: {relative}")


def _catalog(root):
    from robouse_rsi.utils.io.json import atomic_json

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
                    entries.append(
                        {
                            **segment,
                            "path": (prefix / segment["path"]).as_posix(),
                            **(
                                {
                                    "provenance_file": (
                                        prefix / segment["provenance_file"]
                                    ).as_posix()
                                }
                                if segment.get("provenance_file")
                                else {}
                            ),
                            "run_id": source["run_id"],
                            "episode": episode,
                            "task": data.get("task"),
                            "experiment": source["experiment"],
                        }
                    )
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
        "# RoboUse-RSI 训练数据集\n\n"
        "实验日志在 runs；此目录独立保存训练数据和所需图片、视频。可整体搬迁或删除原日志。\n"
        "catalog.json 按来源列出任务、样本数量和机器人片段；source.json 保存来源及文件校验值。\n"
        "sources 下是存储分片，无需逐个日志寻找训练文件。不同动作接口的 LeRobot 数据不强行合并。\n\n"
        "LLaMA-Factory 数据配置（替换路径，dataset 可选一个或多个逗号分隔的注册名称）：\n\n"
        "```yaml\ndataset_dir: /absolute/path/to/collection\nmedia_dir: /absolute/path/to/collection\n"
        f"dataset: {','.join(registry) if registry else '<dataset_info.json 中的名称>'}\n"
        "mask_history: true\ntrain_on_prompt: false\n```\n\n"
        "三类训练用途分别索引：dataset_info.json 为模型蒸馏，robot 为原任务策略，robot_instruction 为模型子任务指令策略。\n"
        "LeRobotDataset 的 root 指向 catalog.json 的 robot[].path 或 robot_instruction[].path（相对此目录）。\n"
        "指令策略每个 segment 只包含同一次委托的连续动作；instruction.json 保留真实指令、教师模型、调用证据和未知的子任务成功状态。\n"
        "动作窗口不能跨 segment；两类机器人视图可能来自同一轨迹，划分训练/验证集时应按原 run_id 分组，不能当成独立示范相加。\n"
        "失败或中断的实验可保留完整执行 chunk；启动即失败、没有完整 chunk 的失败实验和空实验不导出。保留原执行状态与截断标记，训练前按用途选择。\n"
    )
    temporary = root / ".README.tmp"
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(root / "README.md")


def _export(run, stage, source_name, manifest):
    from robouse_rsi.utils.io.json import atomic_json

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
                digest = _digest(source)
                name = destination.as_posix()
                if name in copied and copied[name] != digest:
                    raise ValueError("Training image names collide within the source")
                if name not in copied:
                    copied[name] = _copy(source, stage / destination)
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
                        raise ValueError("Training datasets cannot depend on symlink targets")
                    if path.is_file():
                        _copy(path, stage / path.relative_to(run))
    files = {p.relative_to(stage).as_posix(): _digest(p) for p in stage.rglob("*") if p.is_file()}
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
    from robouse_rsi.config.paths import datasets_root
    from robouse_rsi.utils.io.json import atomic_json

    run = Path(run).resolve()
    with (run / ".recording.lock").open("a+") as run_lock:
        fcntl.flock(run_lock, fcntl.LOCK_EX)
        manifest = _read(run / "manifest.json")
        reason = execution_skip_reason(_read(run / "result.json"), run)
        if reason:
            return mark_skipped(run, manifest, reason)
        if manifest.get("recording", {}).get("primary") not in {"dual-v1", "training-v1"}:
            raise ValueError("Training data must be finalized before publication")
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
