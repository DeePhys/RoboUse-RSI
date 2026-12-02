"""Extract verified training datasets and publish them separately from run logs.

A verified staging tree replaces the journal atomically. Conversion failures
leave the original evidence intact, so dependency/schema errors cannot lose data.
"""

import fcntl
import json
import os
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path

from robouse_rsi.evaluation.records.interaction_records import (
    interaction_paths,
    read_episode_events,
    read_interaction,
)
from robouse_rsi.runtime.datasets.chunks import completed_chunks
from robouse_rsi.runtime.datasets.dialogues import dialogue
from robouse_rsi.runtime.datasets.eligibility import execution_skip_reason, has_samples, skip_export
from robouse_rsi.runtime.datasets.instructions import align_instructions
from robouse_rsi.runtime.datasets.llamafactory import FORMAT, export_episode, write_catalog
from robouse_rsi.runtime.datasets.robot import (
    ROBOT_FORMAT,
    observation_parts,
    split_segments,
    training_frames,
    transitions,
    write_robot,
)


def _json(path, value):
    from robouse_rsi.utils.io.json import atomic_json

    atomic_json(path, value)


def _compact_episode(root, episode_id, *, keep_interactions=False, recover_partial=False):
    directory = root / "episodes" / episode_id
    result = json.loads((directory / "result.json").read_text())
    paths = list(interaction_paths(directory))
    rows = read_episode_events(directory, storage="interactions-v1")
    frames = transitions(rows)
    if not frames and any(
        r["event"] == "call.completed"
        and r["category"] == "benchmark"
        and r["data"].get("operation") == "execute"
        for r in rows
    ):
        raise ValueError(
            "Executed actions have no complete robot transitions; retaining the journal"
        )
    frames, selection = training_frames(frames, rows)
    recovery = None
    if recover_partial:
        frames, recovery = completed_chunks(rows, frames)
        selection["retained_frames"] = len(frames)
        selection["excluded"].extend(recovery["excluded"])
        recovery["execution"] = result.get("execution")
        recovery["truncated"] = True
    segments = split_segments(root, frames)
    robot = [
        write_robot(
            root,
            f"{episode_id}/segment_{index:03d}",
            segment,
            control_offset=segment[0]["control_step"],
        )
        for index, segment in enumerate(segments)
    ]
    labelled, provenance, alignment = align_instructions(
        frames, rows, result, allow_partial=recover_partial
    )
    robot_instruction = []
    for index, segment in enumerate(split_segments(root, labelled, instruction_conditioned=True)):
        dataset = write_robot(
            root,
            f"{episode_id}/segment_{index:03d}",
            segment,
            control_offset=segment[0]["control_step"],
            product="robot_instruction",
        )
        evidence = provenance[segment[0]["instruction_id"]]
        dataset.update(
            {
                "instruction": evidence["instruction"],
                "teacher_model": evidence["teacher_model"],
                "subtask_success": None,
                "quality": evidence["quality"],
                "provenance_file": str(Path(dataset["path"]) / "instruction.json"),
            }
        )
        _json(
            root / dataset["provenance_file"],
            {
                **evidence,
                "source_event_sequences": dataset["source_event_sequences"],
                "control_start": dataset["control_start"],
                "control_end_exclusive": dataset["control_end_exclusive"],
            },
        )
        robot_instruction.append(dataset)
    instruction_index = Path("robot_instruction") / episode_id / "index.json"
    _json(root / instruction_index, {**alignment, "segments": robot_instruction})
    instruction_export = {
        "robot_instruction": robot_instruction,
        "robot_instruction_index": instruction_index.as_posix(),
        "robot_instruction_status": "recorded"
        if robot_instruction
        else "no_verified_instruction_controls",
        "robot_instruction_selection": {k: v for k, v in alignment.items() if k != "delegations"},
    }
    samples, retained, diagnostics = [], set(), defaultdict(list)
    for path in paths:
        grouped = read_interaction(path)
        sample = dialogue(grouped, result) if grouped and grouped[0]["category"] == "llm" else None
        if sample is not None:
            samples.append((path, sample))
            retained.update(r["event_id"] for r in grouped)
    if keep_interactions:
        llm_export = export_episode(root, episode_id, samples)
        # Keep the exact public interaction files and their attachment references.
        # Training samples live outside episodes, so dashboard readers cannot
        # count the same provider call or control frame twice.
        for dataset, segment in zip(robot, segments):
            dataset["source_event_sequences"] = [frame["sequence"] for frame in segment]
        return {
            **llm_export,
            **instruction_export,
            "interactions_path": directory.relative_to(root).as_posix(),
            "robot": robot,
            "robot_status": (
                "recorded"
                if robot
                else "all_controls_filtered"
                if selection["candidate_frames"]
                else "no_complete_control_transitions"
            ),
            "robot_selection": selection,
            "execution_selection": recovery,
            "task": result["task"],
        }
    robot_sequences = {f["sequence"] for f in frames}
    by_sequence = {r["sequence"]: r for r in rows}
    for row in rows:
        if row["event_id"] in retained or row["sequence"] in robot_sequences:
            continue
        if row["category"] == "llm" and row["event"] in {
            "cache",
            "exchanges",
            "codex_transport",
            "requests",
        }:
            continue
        if row["event"] in {"call.started", "call.completed"} and row["data"].get("operation") in {
            "observe",
            "episode_done",
            "update_obs",
        }:
            continue
        # Only ordering, service status, errors and tool feedback remain. Heavy
        # observations/actions now belong to the robot dataset or LLM dialogue.
        data = {
            k: v
            for k, v in row["data"].items()
            if k
            in {
                "operation",
                "error_type",
                "message",
                "traceback",
                "duration_ms",
                "client_returncode",
                "policy_returncode",
                "service_id",
                "session_id",
                "model",
                "reason",
                "status",
                "method",
            }
        }
        if row["event"] == "sdk.event" and row["data"].get("method") == "thread/tokenUsage/updated":
            data["payload"] = row["data"].get("payload", {})
        if row["event"] == "tool_results":
            record = row["data"].get("record", {})
            data["record"] = {
                k: v
                for k, v in record.items()
                if k
                not in {
                    "full_executed_commands_local_only",
                    "full_predicted_commands_local_only",
                }
            }
        diagnostics[row["category"]].append({**row, "data": data})
    # The staged copy is disposable; no original file is removed until all
    # datasets have passed their official reader's validation.
    for path in paths:
        path.unlink()
    samples.sort(key=lambda pair: pair[1]["metadata"]["events"][0]["sequence"])
    for index, (_, sample) in enumerate(samples, 1):
        _json(directory / "llm" / f"round-{index:04d}.json", sample)
    llm_export = export_episode(
        root,
        episode_id,
        [
            (directory / "llm" / f"round-{i:04d}.json", sample)
            for i, (_, sample) in enumerate(samples, 1)
        ],
    )
    for category, records in diagnostics.items():
        for offset in range(0, len(records), 256):
            _json(
                directory / "diagnostics" / f"{category}-{offset // 256:04d}.json",
                {"format": "diagnostics-v1", "events": records[offset : offset + 256]},
            )
    for index, (dataset, segment) in enumerate(zip(robot, segments)):
        _, images, _ = observation_parts(segment[0]["observation"])
        _json(
            directory / "benchmark" / f"trajectory-{index:03d}.json",
            {
                "format": "robot-trajectory-v1",
                "dataset": dataset["path"],
                "cameras": list(images),
                "frames": [
                    {
                        "index": i,
                        "step": f["control_step"],
                        "event": {
                            k: v for k, v in by_sequence[f["sequence"]].items() if k != "data"
                        },
                    }
                    for i, f in enumerate(segment)
                ],
            },
        )
    return {
        **llm_export,
        **instruction_export,
        "robot": robot,
        "robot_status": (
            "recorded"
            if robot
            else "all_controls_filtered"
            if selection["candidate_frames"]
            else "no_complete_control_transitions"
        ),
        "robot_selection": selection,
        "execution_selection": recovery,
        "task": result["task"],
    }


def _prune_attachments(root):
    used = set()

    def visit(value):
        if isinstance(value, dict):
            if isinstance(value.get("artifact_ref"), str):
                used.add(value["artifact_ref"])
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    for path in root.rglob("*.json"):
        if not path.is_relative_to(root / "artifacts"):
            visit(json.loads(path.read_text()))
    # Config references are intentionally included (for example encoded images).
    import yaml

    for pattern in ("*.yaml", "*.yml"):
        for path in root.rglob(pattern):
            if not path.is_relative_to(root / "artifacts"):
                visit(yaml.safe_load(path.read_text()))
    for path in (root / "artifacts").rglob("*"):
        if (
            path.is_file()
            and path.relative_to(root / "artifacts").parts[0] in {"images", "arrays"}
            and path.relative_to(root).as_posix() not in used
        ):
            path.unlink()


def _finalize_local(root):
    root = Path(root).resolve()
    if skip_export(root):
        return {}
    manifest = json.loads((root / "manifest.json").read_text())
    already_finalized = manifest.get("recording", {}).get("primary") in {"training-v1", "dual-v1"}
    if already_finalized:
        if not all(
            data.get("llm_format") == FORMAT
            and all(
                robot.get("format") == ROBOT_FORMAT
                for kind in ("robot", "robot_instruction")
                for robot in data.get(kind, [])
            )
            for data in manifest["datasets"].values()
        ):
            raise ValueError(
                "Previously finalized data uses an unsupported training format; source files were not changed"
            )
        return manifest["datasets"]
    result = json.loads((root / "result.json").read_text())
    if result["execution"]["status"] in {"running", "not_started"}:
        raise ValueError("Cannot finalize a running experiment")
    if manifest.get("recording", {}).get("storage") != "interactions-v1":
        raise ValueError("Training finalization currently requires interactions-v1")
    with tempfile.TemporaryDirectory(prefix=".robouse-rsi-training-", dir=root.parent) as temporary:
        stage = Path(temporary) / "run"
        # Hardlinks keep staging cheap; all modified JSON uses atomic replacement.
        with (root / ".recording.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            snapshot_sequence = (
                (root / ".recording-sequence").read_text()
                if (root / ".recording-sequence").exists()
                else None
            )
            snapshot_manifest = (root / "manifest.json").read_bytes()
            snapshot_result = (root / "result.json").read_bytes()
            shutil.copytree(root, stage, copy_function=os.link)
        keep_interactions = manifest["recording"].get("target", "both") != "training"
        # Recovery always preserves raw evidence, even for a training-only request.
        recover_run = result["execution"]["status"] not in {"completed", "budget_exhausted"}
        if recover_run or any(
            json.loads((stage / "episodes" / name / "result.json").read_text())
            .get("execution", {})
            .get("status")
            not in {"completed", "budget_exhausted"}
            for name in manifest["episodes"]
        ):
            keep_interactions = True
        datasets = {}
        skipped_episodes = {}
        for name in manifest["episodes"]:
            directory = stage / "episodes" / name
            episode_result = json.loads((directory / "result.json").read_text())
            recover_partial = recover_run or episode_result["execution"]["status"] not in {
                "completed",
                "budget_exhausted",
            }
            eligibility = (
                {"execution": {"status": "interrupted"}} if recover_run else episode_result
            )
            reason = execution_skip_reason(eligibility, directory)
            if reason:
                skipped_episodes[name] = reason
                continue
            data = _compact_episode(
                stage, name, keep_interactions=keep_interactions, recover_partial=recover_partial
            )
            if has_samples(data):
                datasets[name] = data
            else:
                skipped_episodes[name] = "no_training_samples"
                # Empty conversion must not replace raw diagnostics, even in
                # training-only mode or a run with other eligible episodes.
                shutil.rmtree(directory)
                shutil.copytree(root / "episodes" / name, directory, copy_function=os.link)
                for kind in ("llm", "robot", "robot_instruction"):
                    path = stage / kind / name
                    if path.exists():
                        shutil.rmtree(path)
        manifest["recording"]["training_export"] = {
            "status": "exported",
            "skipped_episodes": skipped_episodes,
        }
        if not any(has_samples(data) for data in datasets.values()):
            skip_export(root, "no_training_samples")
            return {}
        write_catalog(stage, datasets)
        manifest["recording"].pop("finalization_error", None)
        manifest["recording"]["primary"] = "dual-v1" if keep_interactions else "training-v1"
        manifest["datasets"] = datasets
        _json(stage / "manifest.json", manifest)
        if not keep_interactions:
            _prune_attachments(stage)
        # Validate the same read interface used by the dashboard before replacing.
        for name in manifest["episodes"]:
            read_episode_events(stage / "episodes" / name, storage="interactions-v1")
        with (root / ".recording.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if (
                (
                    (root / ".recording-sequence").read_text()
                    if (root / ".recording-sequence").exists()
                    else None
                )
                != snapshot_sequence
                or (root / "manifest.json").read_bytes() != snapshot_manifest
                or (root / "result.json").read_bytes() != snapshot_result
            ):
                raise RuntimeError(
                    "Experiment changed during dataset finalization; journal retained"
                )
            backup = Path(temporary) / "journal"
            root.rename(backup)
            try:
                stage.rename(root)
            except BaseException:
                backup.rename(root)
                raise
    return datasets


def finalize_training(root, *, dataset_root=None):
    """Extract locally for recovery, then publish independently and detach logs."""
    from robouse_rsi.runtime.datasets.collection import publish_collection

    root = Path(root).resolve()
    manifest = json.loads((root / "manifest.json").read_text())
    if skip_export(root):
        return {}
    if not manifest.get("dataset_store"):
        if not _finalize_local(root):
            return {}
    return publish_collection(root, dataset_root)


def finalize_with_runtime(root, *, dataset_root=None):
    """Keep LeRobot/codec dependencies out of simulator and model processes."""
    import subprocess
    import sys

    from robouse_rsi.config.paths import CODE

    if skip_export(root):
        return {}
    configured = os.environ.get("ROBOUSE_RSI_DATASET_PYTHON")
    local = CODE / ".venvs/datasets/bin/python"
    python = configured or (str(local) if local.is_file() else sys.executable)
    if Path(python).absolute() == Path(sys.executable).absolute():
        return finalize_training(root, dataset_root=dataset_root)
    result = subprocess.run(
        [python, "-m", "robouse_rsi.cli.main", "datasets", "finalize", str(root), "--worker"]
        + (["--output", str(dataset_root)] if dataset_root else []),
        env={**os.environ, "PYTHONPATH": str(CODE) + os.pathsep + os.environ.get("PYTHONPATH", "")},
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(f"Training dataset finalization failed:\n{result.stderr}")
    return json.loads((Path(root) / "manifest.json").read_text())["datasets"]
