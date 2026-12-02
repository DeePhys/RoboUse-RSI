"""Ordered filenames preserve operation grouping, deduplication, and references."""

import hashlib
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pytest

from robouse_rsi.evaluation.records.experiments import events, resolve_artifact
from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.runtime.recording.names_migration import organize_record_names


def _worker(root, index):
    recorder = ExperimentRecorder(root, attach=True)
    episode = recorder.episode()
    image = recorder.encode(np.full((5, 5, 3), 80, dtype=np.uint8))
    operation = f"worker-{index}"
    episode.event(
        "llm",
        "call.started",
        operation_id=operation,
        data={"operation": "generate", "input_ref": image},
    )
    episode.event(
        "llm",
        "call.completed",
        operation_id=operation,
        data={"operation": "generate", "output_ref": index},
    )
    return image


def test_parallel_calls_get_stable_ordered_names_and_deduplicated_images(tmp_path):
    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "interactions"}})
    run.episode()
    with ProcessPoolExecutor(max_workers=3) as pool:
        outputs = list(pool.map(_worker, [str(run.root)] * 6, range(6)))
    assert len({x["artifact_ref"] for x in outputs}) == 1
    assert outputs[0]["artifact_ref"] == "artifacts/images/image-000001.png"
    paths = sorted((run.root / "episodes/episode_000/llm").glob("*.json"))
    assert [p.name for p in paths] == [f"{n:06d}-generate.json" for n in range(1, 7)]
    first_sequences = []
    for path in paths:
        doc = json.loads(path.read_text())
        assert doc["status"] == "completed" and len(doc["events"]) == 2
        assert doc["events"][0]["operation_id"] == doc["events"][1]["operation_id"]
        first_sequences.append(doc["events"][0]["sequence"])
    assert first_sequences == sorted(first_sequences)
    # Reattaching/reconstructing the private index cannot split a completed call.
    (paths[0].parent / ".recording-index").unlink()
    row = json.loads(paths[0].read_text())["events"][0]
    run.episode().event(
        "llm",
        "usage.reported",
        operation_id=row["operation_id"],
        data={"usage": {"output_tokens": 2}},
    )
    assert len(list(paths[0].parent.glob("*.json"))) == 6
    assert len(json.loads(paths[0].read_text())["events"]) == 3


def test_safe_labels_and_event_order(tmp_path):
    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "interactions"}})
    ep = run.episode()
    ep.call("benchmark", "../../Execute Robot!", lambda: None, operation_id="../../operation")
    ep.event("benchmark", "observation.received")
    assert sorted(p.name for p in (ep.directory / "benchmark").glob("*.json")) == [
        "000001-execute_robot.json",
        "000002-observation_received.json",
    ]


def test_rename_updates_dataset_links_without_changing_content(tmp_path):
    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "interactions"}})
    ep = run.episode()
    image = run.encode(np.full((5, 5, 3), 40, dtype=np.uint8))
    ep.call("llm", "generate", lambda: "answer", {"image": image})
    ep.finish("completed")
    run.finish("completed")
    run.close()
    source = next((ep.directory / "llm").glob("*.json"))
    renamed = source.with_name("call-abcdef012345.json")
    source.rename(renamed)
    (source.parent / ".recording-index").unlink()
    # Simulate an older manifest, including training references to old filenames.
    manifest = json.loads((run.root / "manifest.json").read_text())
    manifest["recording"].pop("file_naming")
    (run.root / "manifest.json").write_text(json.dumps(manifest))
    directory = run.root / "llm/episode_000"
    directory.mkdir(parents=True)
    (directory / "index.json").write_text(
        json.dumps({"interaction_path": str(renamed.relative_to(run.root))})
    )
    (directory / "samples.json").write_text(json.dumps([{"images": [image["artifact_ref"]]}]))
    # Verify nested JSON artifacts also have their digest/reference updated.
    nested = {**run.bytes(json.dumps({"image": image}).encode(), ".json"), "encoding": "json"}
    (run.root / "extra.json").write_text(json.dumps({"nested": nested}))
    before = events(run.root, resolve=True)
    from robouse_rsi.evaluation.records.live import LiveExperiments

    store = LiveExperiments(run.root)
    snapshot = store.snapshot(".")
    report = organize_record_names(run.root)
    assert report["changed"]
    refreshed = store.snapshot(".", cursor=snapshot["cursor"])
    assert refreshed["resets"] and refreshed["events"] and not refreshed["errors"]

    def normalize(rows):
        return json.dumps(rows, sort_keys=True, default=lambda value: value.tolist())

    assert normalize(events(run.root, resolve=True)) == normalize(before)
    index = json.loads((directory / "index.json").read_text())
    assert index["interaction_path"].endswith("000001-generate.json")
    assert (run.root / index["interaction_path"]).is_file()
    samples = json.loads((directory / "samples.json").read_text())
    assert (run.root / samples[0]["images"][0]).is_file()
    value = json.loads((run.root / "extra.json").read_text())["nested"]
    assert (
        hashlib.sha256((run.root / value["artifact_ref"]).read_bytes()).hexdigest()
        == value["sha256"]
    )
    assert resolve_artifact(run.root, value)["image"].shape == (5, 5, 3)
    assert not renamed.exists()
    assert organize_record_names(run.root)["changed"] is False


def test_running_experiment_is_not_renamed(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    with pytest.raises(ValueError, match="finished"):
        organize_record_names(run.root)
