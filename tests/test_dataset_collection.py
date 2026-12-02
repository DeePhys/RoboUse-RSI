"""Shared training data survives log deletion, concurrent exports and retries."""

import json
import shutil
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from PIL import Image

from robouse_rsi.core.recording import record_evidence
from robouse_rsi.evaluation.records.dataset_paths import collection_directory, dataset_directory
from robouse_rsi.runtime.datasets.collection import publish_collection
from robouse_rsi.runtime.datasets.recording import _finalize_local, finalize_training
from robouse_rsi.runtime.recording import ExperimentRecorder


def make_run(path):
    run = ExperimentRecorder(path, config={"recording": {"primary": "interactions"}})
    episode = run.episode()
    image = path / "input.png"
    pixels = np.full((8, 8, 3), 70, dtype=np.uint8)
    Image.fromarray(pixels).save(image)

    def invoke():
        record_evidence("llm", "request.submitted", prompt="pick", images=[str(image)], schema={})
        record_evidence("llm", "response.received", body={"raw_text": "grasp"})
        return {"raw_text": "grasp"}

    episode.call("llm", "generate", invoke, {})
    for i in range(2):
        observation = {
            "step": i,
            "instruction": "pick",
            "robot_state": {"q": [i]},
            "images": {"front": pixels},
        }
        episode.event(
            "benchmark",
            "robot.transition",
            data={
                "observation": observation,
                "action": [0.1],
                "next_observation": {**observation, "step": i + 1, "robot_state": {"q": [i + 1]}},
                "fps": 25,
            },
        )
    episode.finish("completed", verdict={"success": False})
    run.finish("completed")
    run.close()
    return run


def test_concurrent_runs_share_catalog_and_remain_readable_without_logs(tmp_path):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    # Identical human names must not collide; run identity, not basename, deduplicates.
    runs = [make_run(tmp_path / "runs" / group / "same-name") for group in ("a", "b")]
    for run in runs:
        _finalize_local(run.root)
    raw = {p: p.read_bytes() for run in runs for p in (run.root / "episodes").rglob("*.json")}
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(publish_collection, [run.root for run in runs]))
    assert all(p.read_bytes() == value for p, value in raw.items())
    collection = collection_directory(runs[0].root)
    assert collection_directory(runs[1].root) == collection
    assert dataset_directory(runs[0].root) != dataset_directory(runs[1].root)
    for run in runs:
        assert not (run.root / "llm").exists() and not (run.root / "robot").exists()
    catalog = json.loads((collection / "catalog.json").read_text())
    assert catalog["totals"] == {
        "runs": 2,
        "llm_samples": 2,
        "robot_frames": 4,
        "robot_instruction_frames": 0,
    }
    before = {
        p.relative_to(collection): p.read_bytes() for p in collection.rglob("*") if p.is_file()
    }
    for run in runs:
        finalize_training(run.root)
    assert before == {
        p.relative_to(collection): p.read_bytes() for p in collection.rglob("*") if p.is_file()
    }
    moved = tmp_path / "portable-training"
    shutil.copytree(collection, moved)
    shutil.rmtree(collection)
    shutil.rmtree(tmp_path / "runs")
    registry = json.loads((moved / "dataset_info.json").read_text())
    assert len(registry) == 2
    for entry in registry.values():
        samples = json.loads((moved / entry["file_name"]).read_text())
        assert samples[0]["conversations"][-1]["value"] == "grasp"
        for name in samples[0]["images"]:
            with Image.open(moved / name) as image:
                image.verify()
    for entry in catalog["robot"]:
        dataset = LeRobotDataset(
            "robouse_rsi/test", root=moved / entry["path"], video_backend="pyav"
        )
        assert len(dataset) == 2 and dataset[1]["observation.images.front"].shape == (3, 8, 8)
        assert dataset[1]["observation.state"].item() == 1


def test_copy_failure_keeps_local_export_and_retry_is_safe(tmp_path, monkeypatch):
    from robouse_rsi.runtime.datasets import collection

    run = make_run(tmp_path / "runs" / "example")
    _finalize_local(run.root)
    manifest = (run.root / "manifest.json").read_bytes()
    original_copy = collection._copy

    def fail_copy(*args):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(collection, "_copy", fail_copy)
    with pytest.raises(OSError, match="disk failure"):
        publish_collection(run.root)
    assert (run.root / "manifest.json").read_bytes() == manifest
    assert (run.root / "llm").is_dir() and (run.root / "robot").is_dir()
    assert not list((tmp_path / "datasets/sources").glob("*/source.json"))
    monkeypatch.setattr(collection, "_copy", original_copy)
    finalize_training(run.root)
    assert not (run.root / "llm").exists()
    assert (
        json.loads((collection_directory(run.root) / "catalog.json").read_text())["totals"]["runs"]
        == 1
    )


def test_missing_published_file_is_not_silently_treated_as_complete(tmp_path):
    run = make_run(tmp_path / "runs/example")
    finalize_training(run.root)
    source = dataset_directory(run.root)
    next((source / "images").glob("*")).unlink()
    with pytest.raises((ValueError, FileNotFoundError)):
        finalize_training(run.root)
    assert (run.root / "episodes/episode_000").is_dir()


def test_collection_cannot_be_inside_its_logs(tmp_path):
    run = make_run(tmp_path / "runs/example")
    _finalize_local(run.root)
    with pytest.raises(ValueError, match="separate"):
        publish_collection(run.root, run.root / "training-store")
    assert (run.root / "robot").is_dir()


@pytest.mark.parametrize("status", ["failed", "interrupted"])
def test_failed_execution_skips_worker_and_keeps_raw_logs(tmp_path, monkeypatch, status):
    import subprocess

    from robouse_rsi.runtime.datasets.recording import finalize_with_runtime

    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    episode.event("runtime", "startup.error", data={"message": "missing service"})
    episode.finish(status)
    run.finish(status)
    raw = {p: p.read_bytes() for p in (run.root / "episodes").rglob("*.json")}

    def no_worker(*args, **kwargs):
        raise AssertionError("Failed runs must not start a dataset worker")

    monkeypatch.setattr(subprocess, "run", no_worker)
    run.close()
    assert finalize_with_runtime(run.root) == {}
    manifest = json.loads((run.root / "manifest.json").read_text())
    assert manifest["recording"]["training_export"] == {
        "status": "skipped",
        "reason": "no_complete_execution_chunk",
    }
    assert not manifest.get("dataset_store") and manifest["datasets"] == {}
    assert all(p.read_bytes() == content for p, content in raw.items())
    assert not (tmp_path / "datasets").exists()
    assert not (run.root / "training").exists()


def test_runtime_error_without_chunk_receipts_is_excluded(tmp_path):
    run = make_run(tmp_path / "run")
    run.finish("failed")
    raw = {p: p.read_bytes() for p in (run.root / "episodes").rglob("*.json")}
    assert finalize_training(run.root) == {}
    assert not (tmp_path / "datasets").exists()
    assert all(p.read_bytes() == content for p, content in raw.items())


@pytest.mark.parametrize("primary", ["both", "training"])
def test_completed_empty_run_is_not_published(tmp_path, primary):
    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": primary}})
    episode = run.episode()
    episode.event("runtime", "capture.finished", data={"frames": 0})
    episode.finish("completed")
    run.finish("completed")
    raw = {p: p.read_bytes() for p in (run.root / "episodes").rglob("*.json")}
    assert finalize_training(run.root) == {}
    assert finalize_training(run.root) == {}
    manifest = json.loads((run.root / "manifest.json").read_text())
    assert manifest["recording"]["training_export"]["reason"] == "no_training_samples"
    assert not manifest.get("dataset_store")
    assert not (tmp_path / "datasets").exists()
    assert not (run.root / "training").exists()
    assert all(p.read_bytes() == content for p, content in raw.items())


def test_completed_run_can_keep_failed_task_but_excludes_bad_episodes(tmp_path):
    run = make_run(tmp_path / "run")
    bad = run.episode("episode_001")
    bad.event("runtime", "startup.error", data={"message": "failed to reset"})
    bad.finish("failed")
    empty = run.episode("episode_002")
    empty.finish("completed")
    run.finish("completed")
    raw = {p: p.read_bytes() for ep in [bad, empty] for p in ep.directory.rglob("*.json")}
    result = finalize_training(run.root)
    assert set(result) == {"episode_000"}
    assert result["episode_000"]["task"]["success"] is False
    assert all(p.read_bytes() == content for p, content in raw.items())
    manifest = json.loads((run.root / "manifest.json").read_text())
    assert manifest["recording"]["training_export"]["skipped_episodes"] == {
        "episode_001": "no_complete_execution_chunk",
        "episode_002": "no_training_samples",
    }
    source = dataset_directory(run.root)
    assert not (source / "llm/episode_001").exists()
    assert not (source / "llm/episode_002").exists()


def test_finalize_cli_reports_skipped_without_dataset_store(tmp_path, capsys):
    from robouse_rsi.cli.commands.datasets import finalize

    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "interactions"}})
    run.episode().finish("failed")
    run.finish("failed")
    run.close()
    assert finalize([str(run.root), "--worker"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["dataset_store"] is None and output["datasets"] == {}
    assert output["training_export"]["status"] == "skipped"


@pytest.mark.parametrize("primary", ["both", "training"])
def test_failed_run_recovers_chunk_and_completed_llm_without_rewriting_outcome(tmp_path, primary):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    from robouse_rsi.evaluation.records.interaction_records import read_episode_events

    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "interactions"}})
    episode = run.episode()
    pixels = np.full((8, 8, 3), 70, dtype=np.uint8)

    def invoke():
        record_evidence("llm", "request.submitted", prompt="move", images=[], schema={})
        record_evidence("llm", "response.received", body={"raw_text": "move forward"})
        return {"raw_text": "move forward"}

    episode.call("llm", "generate", invoke, {})

    def execute():
        for i in range(2):
            observation = {
                "step": i,
                "instruction": "move",
                "robot_state": {"q": [i]},
                "images": {"front": pixels},
            }
            record_evidence(
                "benchmark",
                "robot.transition",
                observation=observation,
                action=[0.1],
                next_observation={**observation, "step": i + 1},
                fps=25,
            )
        return {"requested": 2, "executed": 2, "status": "completed"}

    episode.call("benchmark", "execute", execute, {"actions": [{}, {}]})

    def timeout():
        record_evidence("llm", "request.submitted", prompt="next", images=[], schema={})
        raise TimeoutError("simulated provider timeout")

    with pytest.raises(TimeoutError):
        episode.call("llm", "generate", timeout, {})
    episode.finish("error")
    run.finish("error")
    run.close()
    manifest = json.loads((run.root / "manifest.json").read_text())
    manifest["recording"]["target"] = primary
    (run.root / "manifest.json").write_text(json.dumps(manifest))
    raw = {p: p.read_bytes() for p in (run.root / "episodes").rglob("*.json")}
    outcome = (run.root / "result.json").read_bytes()
    result = finalize_training(run.root, dataset_root=tmp_path / "datasets")
    data = result["episode_000"]
    assert data["llm_samples"] == 1
    assert data["excluded_llm_samples"] == 1
    assert data["robot"][0]["frames"] == 2
    assert data["execution_selection"]["truncated"] is True
    assert data["execution_selection"]["execution"]["status"] == "error"
    assert all(p.read_bytes() == content for p, content in raw.items())
    assert (run.root / "result.json").read_bytes() == outcome
    source = dataset_directory(run.root)
    ds = LeRobotDataset(
        "robouse_rsi/test", root=source / data["robot"][0]["path"], video_backend="pyav"
    )
    assert len(ds) == 2
    assert ds[1]["observation.images.front"].shape == (3, 8, 8)
    assert read_episode_events(episode.directory, storage="interactions-v1")
    assert finalize_training(run.root) == result
