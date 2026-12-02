"""Observed model instructions label only causally verified, executed controls."""

import copy
import json
import shutil

import numpy as np
import pytest
from PIL import Image

from robouse_rsi.core.recording import record_evidence
from robouse_rsi.evaluation.records.dataset_paths import dataset_directory
from robouse_rsi.evaluation.records.interaction_records import read_episode_events
from robouse_rsi.runtime.datasets.instructions import _tool_calls, align_instructions
from robouse_rsi.runtime.datasets.recording import finalize_training
from robouse_rsi.runtime.datasets.robot import split_segments, training_frames, transitions
from robouse_rsi.runtime.recording import ExperimentRecorder


def make_run(
    path,
    instructions=("Fold left sleeve inward.", "Fold right sleeve inward."),
    *,
    response_wrapper=None,
):
    run = ExperimentRecorder(path, config={"recording": {"primary": "interactions"}})
    ep = run.episode()
    pixels = np.full((8, 8, 3), 90, dtype=np.uint8)
    image = path / "input.png"
    Image.fromarray(pixels).save(image)
    for decision, instruction in enumerate(instructions):
        args = {"policy": "pi05", "instruction": instruction, "max_steps": 2}
        answer = json.dumps({"kind": "call", "calls": [{"name": "policy.run", "arguments": args}]})

        def model():
            if response_wrapper:
                record_evidence(
                    "llm",
                    "request.submitted",
                    body={
                        "model": "teacher-actual",
                        "messages": [{"role": "user", "content": "Fold the clothes neatly."}],
                    },
                )
                body = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{"function": {"name": response_wrapper, "arguments": answer}}],
                }
            else:
                record_evidence(
                    "llm",
                    "request.submitted",
                    prompt="Fold the clothes neatly.",
                    images=[str(image)],
                    schema={},
                )
                body = {"raw_text": answer}
            record_evidence("llm", "response.received", body=body)
            return json.loads(answer)

        def delegate():
            ep.call("policy", "predict_actions", lambda: [[0.1], [0.2]], args)
            for step in range(decision * 2, decision * 2 + 2):

                def execute():
                    before = {
                        "step": step,
                        "instruction": "Fold the clothes neatly.",
                        "robot_state": {"q": [step]},
                        "images": {"front": pixels},
                    }
                    ep.event(
                        "benchmark",
                        "robot.transition",
                        data={
                            "observation": before,
                            "action": {"joint_target": [step + 0.25]},
                            "next_observation": {
                                **before,
                                "step": step + 1,
                                "robot_state": {"q": [step + 1]},
                            },
                            "fps": 25,
                            "action_schema": {"fields": ["stale_ee_pose"]},
                        },
                    )
                    return {"executed": 1, "status": "completed"}

                ep.call("benchmark", "execute", execute, {"source": "pi05"})
            return {"executed_steps": 2, "data": {"stop_reason": "step_budget"}}

        with ep.scope(f"decision-{decision}"):
            ep.call(
                "llm",
                "generate",
                model,
                {},
                role="planner",
                metadata={"model": None if response_wrapper else "teacher-test"},
            )
            ep.call("runtime", "policy.run", delegate, args)
    ep.finish("completed", verdict={"success": False})
    run.finish("completed")
    run.close()
    return run


def evidence(run):
    directory = run.root / "episodes/episode_000"
    rows = read_episode_events(directory, storage="interactions-v1")
    frames, _ = training_frames(transitions(rows), rows)
    outcome = json.loads((directory / "result.json").read_text())
    return frames, rows, outcome


def test_three_products_are_independent_and_instruction_boundaries_survive_relocation(tmp_path):
    import pyarrow.parquet as pq
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    run = make_run(tmp_path / "runs/run")
    raw = {p.relative_to(run.root): p.read_bytes() for p in (run.root / "episodes").rglob("*.json")}
    collection = tmp_path / "collection"
    finalize_training(run.root, dataset_root=collection)
    assert all((run.root / p).read_bytes() == value for p, value in raw.items())
    manifest = json.loads((run.root / "manifest.json").read_text())
    data = manifest["datasets"]["episode_000"]
    source = dataset_directory(run.root)
    assert data["llm_samples"] == 2
    assert data["llm_path"] == "llm/episode_000"
    assert data["robot_instruction_index"] == "robot_instruction/episode_000/index.json"
    assert (source / data["robot_instruction_index"]).is_file()
    assert not (source / "training").exists()
    assert not (run.root / "llm").exists()
    registry = json.loads((collection / "dataset_info.json").read_text())
    assert next(iter(registry.values()))["file_name"].endswith("/llm/episode_000/samples.json")
    assert len(data["robot"]) == 1 and data["robot"][0]["frames"] == 4
    assert [s["frames"] for s in data["robot_instruction"]] == [2, 2]
    samples = json.loads((source / data["llm_file"]).read_text())
    assert (
        json.loads(samples[0]["conversations"][-1]["value"])["calls"][0]["arguments"]["instruction"]
        == "Fold left sleeve inward."
    )
    schema = data["robot"][0]["action_schema"]
    assert schema["fields"] == ["joint_target"] and schema["declared_fields"] == ["stale_ee_pose"]
    ordinary = LeRobotDataset(
        "test/task", root=source / data["robot"][0]["path"], video_backend="pyav"
    )
    assert ordinary[0]["task"] == "Fold the clothes neatly."
    catalog = json.loads((collection / "catalog.json").read_text())
    assert catalog["totals"] == {
        "runs": 1,
        "llm_samples": 2,
        "robot_frames": 4,
        "robot_instruction_frames": 4,
    }
    assert len(catalog["robot_instruction"]) == 2
    relative_source = source.relative_to(collection)
    finalize_training(run.root, dataset_root=collection)
    assert json.loads((collection / "catalog.json").read_text()) == catalog
    shutil.rmtree(run.root)
    moved = tmp_path / "relocated"
    collection.rename(moved)
    for index, segment in enumerate(data["robot_instruction"]):
        root = moved / relative_source / segment["path"]
        ds = LeRobotDataset("test/instruction", root=root, video_backend="pyav")
        assert ds[0]["task"] == segment["instruction"]
        assert ds[0]["observation.images.front"].shape == (3, 8, 8)
        assert segment["control_start"] == index * 2
        assert segment["control_end_exclusive"] == index * 2 + 2
        table = pq.read_table(root / "data/chunk-000/file-000.parquet").to_pylist()
        assert [r["action"] for r in table] == [index * 2 + 0.25, index * 2 + 1.25]
        proof = json.loads((moved / relative_source / segment["provenance_file"]).read_text())
        assert proof["teacher_model"] == "teacher-test" and proof["teacher_role"] == "planner"
        assert proof["episode_task"]["success"] is False and proof["subtask_success"] is None
        assert proof["quality"] == "executed_not_semantically_verified"
    for sample in samples:
        assert all((moved / p).is_file() for p in sample["images"])


@pytest.mark.parametrize(
    "damage,reason",
    [
        ("response", "missing_or_ambiguous_model_instruction"),
        ("instruction", "policy_input_mismatch_or_incomplete"),
        ("prediction_failure", "policy_input_mismatch_or_incomplete"),
        ("receipt", "missing_execution_call_evidence"),
        ("parent", "no_policy_delegation"),
        ("duplicate_call", "missing_or_ambiguous_model_instruction"),
    ],
)
def test_missing_or_ambiguous_evidence_never_becomes_a_label(tmp_path, damage, reason):
    run = make_run(tmp_path / "run", instructions=("Fold left sleeve inward.",))
    frames, rows, outcome = evidence(run)
    rows = copy.deepcopy(rows)
    for row in rows:
        if damage == "response" and row["event"] == "response.received":
            row["event"] = "unobserved"
        if damage == "duplicate_call" and row["event"] == "response.received":
            content = json.loads(row["data"]["body"]["raw_text"])
            content["calls"] *= 2
            row["data"]["body"]["raw_text"] = json.dumps(content)
        if (
            row["category"] == "policy"
            and row["event"] == "call.started"
            and damage == "instruction"
        ):
            row["data"]["input_ref"]["instruction"] = "different instruction"
        if (
            row["category"] == "policy"
            and row["event"] == "call.completed"
            and damage == "prediction_failure"
        ):
            row["event"] = "call.failed"
        if row["data"].get("operation") == "execute":
            if damage == "receipt" and row["event"] == "call.completed":
                row["data"]["output_ref"]["executed"] = 0
            if damage == "parent":
                row["parent_operation_id"] = None
    labelled, _, report = align_instructions(frames, rows, outcome)
    assert labelled == []
    assert {item["reason"] for item in report["excluded"]} == {reason}


def test_repeated_instruction_and_control_gaps_are_distinct_episodes(tmp_path):
    run = make_run(tmp_path / "run", instructions=("Fold inward.", "Fold inward."))
    frames, rows, outcome = evidence(run)
    labelled, _, report = align_instructions(frames, rows, outcome)
    assert report["retained_frames"] == 4
    assert len(split_segments(run.root, labelled, instruction_conditioned=True)) == 2
    # The missing control belongs to a filtered harness action, not to the next state.
    assert (
        len(
            split_segments(
                run.root, [labelled[0], labelled[2], labelled[3]], instruction_conditioned=True
            )
        )
        == 2
    )
    assert (
        len(split_segments(run.root, [labelled[0], labelled[2]], instruction_conditioned=False))
        == 2
    )


def test_native_tool_calls_are_supported_but_malformed_calls_are_not_labels():
    args = {"policy": "pi05", "instruction": "fold"}
    tool = {"tool_calls": [{"function": {"name": "policy.run", "arguments": json.dumps(args)}}]}
    assert _tool_calls(tool) == [{"name": "policy.run", "arguments": args}]
    assert _tool_calls({"content": '{"calls": null}'}) == []
    code = {"name": "python", "arguments": {"code": "robo.pi0_pick(prompt)"}}
    assert _tool_calls({"content": json.dumps({"decision": code})}) == [code]
    assert _tool_calls({"tool_calls": [None, {"function": None}]}) == []


@pytest.mark.parametrize("wrapper", ["act", "submit_decision"])
def test_structured_provider_function_names_keep_instruction_causality(tmp_path, wrapper):
    run = make_run(
        tmp_path / "run", instructions=("Lift the visible object.",), response_wrapper=wrapper
    )
    frames, rows, outcome = evidence(run)
    labelled, provenance, alignment = align_instructions(frames, rows, outcome)
    assert len(labelled) == 2
    proof = next(iter(provenance.values()))
    assert proof["instruction"] == "Lift the visible object."
    assert proof["teacher_model"] == "teacher-actual"
    assert len(proof["policy_prediction_operation_ids"]) == 1
    # An envelope in a user prompt is not an observed assistant instruction.
    for row in rows:
        if row["event"] == "response.received":
            row["data"]["body"] = {"role": "assistant", "content": "No policy call."}
    assert align_instructions(frames, rows, outcome)[0] == []


def test_failed_delegation_retains_instruction_for_complete_chunk_only(tmp_path):
    from robouse_rsi.runtime.datasets.chunks import completed_chunks

    run = make_run(tmp_path / "run", instructions=("Move the visible object.",))
    frames, rows, outcome = evidence(run)
    for row in rows:
        if (
            row["category"] == "runtime"
            and row["data"].get("operation") == "policy.run"
            and row["event"] == "call.completed"
        ):
            row["event"] = "call.failed"
            row["data"] = {"operation": "policy.run", "error_type": "TimeoutError"}
    selected, _ = completed_chunks(rows, frames)
    assert len(selected) == 2
    assert not align_instructions(selected, rows, outcome)[0]
    labelled, provenance, _ = align_instructions(selected, rows, outcome, allow_partial=True)
    assert len(labelled) == 2
    assert next(iter(provenance.values()))["delegation_status"] == "call.failed"
    assert all(f["instruction"] == "Move the visible object." for f in labelled)
    damaged = copy.deepcopy(rows)
    for row in damaged:
        if row["category"] == "policy" and row["event"] == "call.started":
            row["data"]["input_ref"]["instruction"] = "unrelated instruction"
    assert not align_instructions(selected, damaged, outcome, allow_partial=True)[0]
