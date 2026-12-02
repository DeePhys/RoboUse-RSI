"""Primary training data: observed model text, executed actions, official round trips."""

import io
import json

import numpy as np
import pytest
from PIL import Image

from robouse_rsi.core.recording import record_evidence
from robouse_rsi.evaluation.records.dataset_paths import collection_directory, dataset_directory
from robouse_rsi.evaluation.records.experiments import events
from robouse_rsi.evaluation.records.training import load_dialogue
from robouse_rsi.evaluation.records.training_records import dataset_cell
from robouse_rsi.runtime.datasets.recording import finalize_with_runtime
from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.ui.views.conversations import conversations
from robouse_rsi.ui.views.presentation import EventPresentation


def model_call(episode, image):
    text = '{ "actions": [1, 2], "note": "保留原始空白" }\n'

    def invoke():
        record_evidence(
            "llm",
            "request.submitted",
            prompt="看图后调用动作。",
            images=[image],
            schema={"type": "object"},
        )
        record_evidence(
            "llm",
            "response.received",
            body={"raw_text": text},
            usage={"input_tokens": 10, "output_tokens": 3},
        )
        return {
            "id": "codex-test",
            "output": [
                {"type": "function_call", "name": "act", "call_id": "synthetic", "arguments": text}
            ],
        }

    episode.call("llm", "generate", invoke, {"irrelevant_adapter_wrapper": True}, role="planner")
    return text


def test_primary_dialogue_contains_verbatim_target_and_readable_images(tmp_path):
    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "training"}})
    ep = run.episode()
    image = tmp_path / "image.png"
    Image.fromarray(np.full((8, 8, 3), 42, dtype=np.uint8)).save(image)
    original = model_call(ep, str(image))
    ep.finish("completed", verdict={"success": False})
    run.finish("completed")
    run.close()
    manifest = json.loads((run.root / "manifest.json").read_text())
    assert manifest["recording"]["primary"] == "training-v1"
    paths = list((ep.directory / "llm").glob("round-*.json"))
    assert len(paths) == 1
    document = json.loads(paths[0].read_text())
    assert document["messages"][-1] == {"role": "assistant", "content": original}
    assert document["training"]["eligible"] is True
    assert document["training"]["target_message_index"] == 1
    assert "adapter_input" not in document and "output" not in document
    assert "synthetic" not in json.dumps(document["messages"])
    sample = load_dialogue(paths[0])
    assert isinstance(sample["messages"][0]["content"][1]["image"], Image.Image)
    assert sample["metadata"]["task"]["success"] is False
    view = conversations(events(run.root, category="llm"), EventPresentation(run.root), "completed")
    assert len(view["items"]) == 1 and not view["errors"]
    assert len(view["items"][0]["interaction"]["input_images"]) == 1
    with pytest.raises(ValueError, match="finalized"):
        ep.event("runtime", "late.event")


def test_lerobot_preserves_control_alignment_and_uses_no_numpy_sidecars(tmp_path):
    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "training"}})
    ep = run.episode()
    for i in range(3):
        before = {
            "step": i,
            "instruction": "pick",
            "robot_state": {"joints": [i, i + 1]},
            "images": {"front": np.full((8, 8, 3), i * 30, dtype=np.uint8)},
        }
        after = {**before, "step": i + 1, "robot_state": {"joints": [i + 1, i + 2]}}
        ep.event(
            "benchmark",
            "robot.transition",
            data={
                "observation": before,
                "action": [0.1, i],
                "next_observation": after,
                "fps": 25,
                "action_schema": {"interface": "test", "action_type": "joint"},
            },
        )
    ep.finish("completed", verdict={"success": True})
    run.finish("completed")
    run.close()
    manifest = json.loads((run.root / "manifest.json").read_text())
    segment = manifest["datasets"]["episode_000"]["robot"][0]
    assert segment["frames"] == 3
    directory = dataset_directory(run.root) / segment["path"]
    info = json.loads((directory / "meta/info.json").read_text())
    assert info["codebase_version"] == "v3.0"
    assert info["features"]["observation.images.front"]["dtype"] == "video"
    assert (directory / "videos/observation.images.front/chunk-000/file-000.mp4").is_file()
    import pyarrow.parquet as pq

    table = pq.read_table(directory / "data/chunk-000/file-000.parquet")
    assert "observation.images.front" not in table.column_names
    assert table["action"].to_pylist() == [[pytest.approx(0.1), i] for i in range(3)]
    metadata = pq.read_table(directory / "meta/episodes/chunk-000/file-000.parquet").to_pylist()[0]
    assert metadata["videos/observation.images.front/from_timestamp"] == 0
    assert metadata["videos/observation.images.front/to_timestamp"] == pytest.approx(3 / 25)
    assert not (dataset_directory(run.root) / segment["path"] / "images").exists()
    ref = {"robot_ref": segment["path"], "frame": 1}
    assert dataset_cell(run.root, {**ref, "feature": "observation.state"}) == [1, 2]
    assert dataset_cell(run.root, {**ref, "feature": "next.observation.state"}) == [2, 3]
    assert dataset_cell(run.root, {**ref, "feature": "timestamp"}) == pytest.approx(1 / 25)
    value = dataset_cell(run.root, {**ref, "feature": "observation.images.front"})
    np.testing.assert_allclose(np.asarray(Image.open(io.BytesIO(value["bytes"]))), 30, atol=2)
    assert not list((run.root / "artifacts").rglob("*.npy"))
    assert not list((run.root / "artifacts").rglob("*.png"))
    rows = events(run.root, category="benchmark")
    assert len([r for r in rows if r["event"] == "robot.frame"]) == 3
    presentation = EventPresentation(run.root).describe(rows[0])
    assert presentation["observation"] and len(presentation["images"]) == 1
    with pytest.raises(ValueError, match="leaves"):
        dataset_cell(run.root, {**ref, "robot_ref": "../outside", "feature": "action"})


def test_unknown_fps_never_destroys_the_journal(tmp_path):
    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "training"}})
    ep = run.episode()
    obs = {"instruction": "test", "robot_state": {"q": [0]}, "images": {}}
    ep.event(
        "benchmark",
        "robot.transition",
        data={"observation": obs, "action": [0], "next_observation": obs, "fps": None},
    )
    ep.finish("completed")
    run.finish("completed")
    before = {p.relative_to(run.root): p.read_bytes() for p in run.root.rglob("*.json")}
    with pytest.raises((ValueError, RuntimeError), match="frequency"):
        finalize_with_runtime(run.root)
    assert {p.relative_to(run.root): p.read_bytes() for p in run.root.rglob("*.json")} == before


def test_legacy_codex_output_is_not_silently_labelled_verbatim(tmp_path):
    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "training"}})
    ep = run.episode()

    def invoke():
        record_evidence("llm", "request.submitted", prompt="task", images=[], schema={})
        return {"id": "codex-old", "output": [{"arguments": '{"actions": [1]}'}]}

    ep.call("llm", "generate", invoke, {})

    # Keep one valid interaction so the run is nonempty; the reconstructed
    # response itself must still be excluded from training.
    def valid():
        record_evidence("llm", "request.submitted", prompt="task", images=[], schema={})
        record_evidence("llm", "response.received", body={"raw_text": "observed reply"})
        return {"raw_text": "observed reply"}

    ep.call("llm", "generate", valid, {})
    ep.finish("completed")
    run.finish("completed")
    run.close()
    path = ep.directory / "llm/round-0001.json"
    with pytest.raises(ValueError, match="excluded"):
        load_dialogue(path)
    assert (
        load_dialogue(path, include_ineligible=True)["training"]["target_provenance"]
        == "reconstructed_json_not_verbatim"
    )


def test_training_robot_image_is_served_from_video(tmp_path):
    import threading
    from http.client import HTTPConnection
    from urllib.parse import urlencode

    from robouse_rsi.ui.server import DashboardServer

    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "training"}})
    ep = run.episode()
    observation = {
        "step": 0,
        "instruction": "test",
        "robot_state": {"q": [0.0]},
        "images": {"front": np.full((8, 8, 3), 120, dtype=np.uint8)},
    }
    ep.event(
        "benchmark",
        "robot.transition",
        data={
            "observation": observation,
            "action": [0.5],
            "next_observation": {**observation, "step": 1},
            "fps": 25,
        },
    )
    ep.finish("completed")
    run.finish("completed")
    run.close()
    with DashboardServer(run.root, port=0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            client.request("GET", "/api/events?run=.")
            response = client.getresponse()
            page = json.loads(response.read())
            assert response.status == 200 and not page["errors"]
            frame = next(r for r in page["events"] if r["event"] == "robot.frame")
            ref = frame["data"]["output_ref"]["images"]["front"]
            client.request(
                "GET",
                "/api/robot-image?"
                + urlencode(
                    {"run": ".", "dataset": ref["robot_ref"], "frame": 0, "feature": ref["feature"]}
                ),
            )
            response = client.getresponse()
            image = response.read()
            assert response.status == 200 and image.startswith(b"\x89PNG")
            assert abs(int(np.asarray(Image.open(io.BytesIO(image)))[0, 0, 0]) - 120) <= 2
            client.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)


def test_tool_feedback_remains_linked_without_fabricating_a_model_tool_call(tmp_path):
    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "training"}})
    ep = run.episode()
    image = tmp_path / "i.png"
    Image.fromarray(np.zeros((8, 8, 3), dtype=np.uint8)).save(image)
    model_call(ep, str(image))
    ep.event(
        "runtime",
        "tool_results",
        data={"record": {"call_id": "synthetic", "executed_step_interval": [0, 1]}},
    )
    ep.finish("completed")
    run.finish("completed")
    run.close()
    result = conversations(events(run.root), EventPresentation(run.root), "completed")
    assert result["items"][0]["interaction"]["feedback"][0]["result"]["executed_step_interval"] == [
        0,
        1,
    ]


def test_live_cursor_reloads_when_journal_becomes_training_data(tmp_path):
    from robouse_rsi.evaluation.records.live import LiveExperiments

    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "training"}})
    ep = run.episode()
    image = tmp_path / "i.png"
    Image.fromarray(np.zeros((8, 8, 3), dtype=np.uint8)).save(image)
    model_call(ep, str(image))
    store = LiveExperiments(run.root)
    before = store.snapshot(".")
    ep.finish("completed")
    run.finish("completed")
    run.close()
    after = store.snapshot(".", cursor=before["cursor"])
    assert after["resets"] and after["events"] and not after["errors"]
    assert any(r["event"] == "call.completed" for r in after["events"])
    assert store.snapshot(".", cursor=after["cursor"])["events"] == []


def test_dual_default_preserves_json_attachments_and_one_ui_event_stream(tmp_path):
    from robouse_rsi.config.recording import validate_recording
    from robouse_rsi.evaluation.records.experiments import resolve_artifact
    from robouse_rsi.evaluation.records.interaction_records import interaction_paths

    validate_recording({"primary": "both"})
    run = ExperimentRecorder(tmp_path / "run")
    ep = run.episode()
    image = tmp_path / "input.png"
    pixels = np.full((8, 8, 3), 73, dtype=np.uint8)
    Image.fromarray(pixels).save(image)
    answer = model_call(ep, str(image))
    # Different native command schemas still belong to the same continuous
    # episode in the original JSON; the training manifest links each segment.
    for i, action in enumerate(({"joint": [0.1, 0.2]}, {"pose": [0.3, 0.4, 0.5]})):
        observation = {
            "step": i,
            "instruction": "test dual storage",
            "robot_state": {"joints": np.array([i, i + 1], dtype=np.float32)},
            "images": {"front": pixels},
        }
        ep.event(
            "benchmark",
            "robot.transition",
            data={
                "observation": observation,
                "action": action,
                "next_observation": {**observation, "step": i + 1},
                "fps": 25,
                "action_schema": {"interface": "test", "representation": "native_command"},
            },
        )
    ep.finish("completed")
    run.finish("completed")
    original = {p: p.read_bytes() for p in interaction_paths(ep.directory)}
    attachments = {p: p.read_bytes() for p in (run.root / "artifacts").rglob("*") if p.is_file()}
    before = events(run.root)
    run.close()
    assert {p: p.read_bytes() for p in original} == original
    assert {p: p.read_bytes() for p in attachments} == attachments
    assert events(run.root) == before  # No duplicate events or fabricated replacements.
    manifest = json.loads((run.root / "manifest.json").read_text())
    assert manifest["recording"]["primary"] == "dual-v1"
    datasets = manifest["datasets"]["episode_000"]
    path = dataset_directory(run.root) / datasets["llm_file"]
    sample = json.loads(path.read_text())[0]
    assert sample["conversations"][-1]["value"] == answer
    assert sample["conversations"][0]["value"].count("<image>") == len(sample["images"]) == 1
    assert (collection_directory(run.root) / sample["images"][0]).is_file()
    index = json.loads((dataset_directory(run.root) / datasets["llm_index"]).read_text())["samples"]
    assert (run.root / index[0]["metadata"]["interaction_path"]) in original
    assert not list(path.parent.glob("round-*.json"))
    catalog = json.loads((collection_directory(run.root) / "dataset_info.json").read_text())
    assert catalog[datasets["llm_dataset"]]["formatting"] == "sharegpt"
    assert len(datasets["robot"]) == 2
    robot_rows = [r for r in before if r["event"] == "robot.transition"]
    for i, segment in enumerate(datasets["robot"]):
        assert segment["control_start"] == i
        assert segment["source_event_sequences"] == [robot_rows[i]["sequence"]]
        assert (
            dataset_cell(
                run.root,
                {"robot_ref": segment["path"], "frame": 0, "feature": "robouse_rsi.control_step"},
            )
            == i
        )
        np.testing.assert_array_equal(
            resolve_artifact(run.root, robot_rows[i]["data"]["observation"]["images"]["front"]),
            pixels,
        )
    view = conversations(events(run.root), EventPresentation(run.root), "completed")
    assert len(view["items"]) == 1 and not view["errors"]
    assert finalize_with_runtime(run.root) == manifest["datasets"]
    assert events(run.root) == before
    with pytest.raises(ValueError, match="finalized"):
        ep.event("runtime", "late.event")


def test_harness_holds_stay_in_raw_logs_but_not_training_controls(tmp_path):
    from robouse_rsi.evaluation.records.interaction_records import interaction_paths

    run = ExperimentRecorder(tmp_path / "run")
    ep = run.episode()
    image = tmp_path / "input.png"
    Image.fromarray(np.zeros((8, 8, 3), dtype=np.uint8)).save(image)
    model_call(ep, str(image))  # Its rejected proposal is still a real LLM response.

    def reject():
        raise ValueError("IK continuity rejected before execution")

    with pytest.raises(ValueError, match="IK continuity"):
        ep.call("benchmark", "execute", reject, {"joint": [1, 2]})
    ep.call("llm", "generate", lambda: {"local_safety_hold": True}, {})
    original_input = {"messages": [{"role": "user", "content": "IK rejected; replan."}]}

    def replan():
        record_evidence("llm", "request.submitted", body=original_input)
        record_evidence("llm", "response.received", body={"raw_text": "hold the grasp"})
        return {"raw_text": "hold the grasp"}

    for i in range(3):
        # Only the middle frame is a proven harness hold. Equal commands from
        # the model on either side must survive, without bridging across it.
        if i == 1:
            ep.event("runtime", "safety_holds", data={"record": {"event": "dispatched", "step": i}})
        observation = {"step": i, "instruction": "pick", "robot_state": {"q": [0, 0]}, "images": {}}
        ep.event(
            "benchmark",
            "robot.transition",
            data={
                "observation": observation,
                "action": [0, 0],
                "next_observation": {**observation, "step": i + 1},
                "fps": 25,
            },
        )
        if i == 1:
            ep.event(
                "runtime",
                "safety_holds",
                data={
                    "record": {
                        "type": "local_safety_hold_result",
                        "executed": True,
                        "executed_step_interval": [i, i + 1],
                    }
                },
            )
    ep.call("llm", "generate", replan, original_input)
    ep.finish("completed")
    run.finish("completed")
    raw = {p: p.read_bytes() for p in interaction_paths(ep.directory)}
    run.close()
    assert {p: p.read_bytes() for p in raw} == raw
    manifest = json.loads((run.root / "manifest.json").read_text())
    info = manifest["datasets"]["episode_000"]
    assert info["llm_samples"] == 2  # No local-only pseudo conversation.
    samples = json.loads((dataset_directory(run.root) / info["llm_file"]).read_text())
    assert samples[1]["conversations"][0]["value"] == original_input["messages"][0]["content"]
    assert info["robot_selection"]["candidate_frames"] == 3
    assert info["robot_selection"]["retained_frames"] == 2
    assert info["robot_selection"]["excluded"][0]["reason"] == "harness_safety_hold"
    assert [s["control_start"] for s in info["robot"]] == [0, 2]
    for segment in info["robot"]:
        assert segment["frames"] == 1
        assert (
            dataset_cell(
                run.root,
                {"robot_ref": segment["path"], "frame": 0, "feature": "robouse_rsi.control_step"},
            )
            == segment["control_start"]
        )


def test_robot_selection_requires_provenance_and_keeps_original_steps():
    from robouse_rsi.runtime.datasets.robot import training_frames

    frames = [
        {"sequence": 1, "observation": {"step": 0}, "action_source": "harness_safety_hold"},
        {"sequence": 2, "observation": {"step": 1}, "executed": False},
        {"sequence": 3, "observation": {"step": 1}},
    ]
    selected, report = training_frames(frames, [])
    assert [f["control_step"] for f in selected] == [1]
    assert [item["reason"] for item in report["excluded"]] == [
        "harness_safety_hold",
        "not_executed",
    ]
    rows = [
        {
            "sequence": 10,
            "category": "runtime",
            "event": "safety_holds",
            "data": {
                "record": {
                    "type": "local_safety_hold_result",
                    "executed": True,
                    "executed_step_interval": [1, 2],
                }
            },
        }
    ]
    assert training_frames([frames[-1]], rows)[0]  # Missing dispatch is not proof.
    without_steps = [{**f, "observation": {}} for f in frames]
    assert training_frames(without_steps, [])[0][0]["control_step"] == 1


def test_legacy_icl_rejection_hold_then_ten_controls_exports_only_ten():
    from robouse_rsi.runtime.datasets.robot import training_frames, transitions

    rows = []

    def emit(category, event, data, operation=None):
        rows.append(
            {
                "sequence": len(rows) + 1,
                "category": category,
                "event": event,
                "data": data,
                "operation_id": operation,
            }
        )

    def observe():
        emit(
            "benchmark",
            "call.completed",
            {
                "operation": "observe",
                "output_ref": {
                    "vision": {},
                    "state": {"q": [0]},
                    "additional_info": {"frequency": 25},
                },
            },
        )

    def execute(identifier, action, rejected=False):
        emit("benchmark", "call.started", {"operation": "execute", "input_ref": action}, identifier)
        emit(
            "benchmark",
            "call.failed" if rejected else "call.completed",
            {"operation": "execute"},
            identifier,
        )

    observe()
    execute("rejected", {"left_ee_pose": [1, 2, 3]}, rejected=True)
    observe()
    emit("runtime", "safety_holds", {"record": {"event": "dispatched", "step": 0}})
    execute("hold", {"left_arm_joint_state": [0]})
    observe()
    emit(
        "runtime",
        "safety_holds",
        {
            "record": {
                "type": "local_safety_hold_result",
                "executed": True,
                "executed_step_interval": [0, 1],
            }
        },
    )
    for index in range(10):
        execute(f"model-{index}", {"left_ee_pose": [0, 0, index / 100]})
        observe()
    candidates = transitions(rows)
    selected, report = training_frames(candidates, rows)
    assert len(candidates) == 11 and len(selected) == 10
    assert [f["control_step"] for f in selected] == list(range(1, 11))
    assert len(report["excluded"]) == 1
    assert all("left_ee_pose" in f["action"] for f in selected)
