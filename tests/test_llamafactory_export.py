"""LLaMA-Factory schema, loss target, and source-preserving export."""

import json

import numpy as np
import pytest
from PIL import Image

from openrsi.runtime.datasets.llamafactory import sharegpt
from openrsi.runtime.datasets.recording import finalize_with_runtime
from openrsi.runtime.recording import ExperimentRecorder


def sample(messages):
    return {
        "messages": messages,
        "training": {"eligible": True, "target_message_index": len(messages) - 1},
    }


def test_sharegpt_merges_user_blocks_and_keeps_tool_turns(tmp_path):
    value = sample(
        [
            {"role": "system", "content": "Use tools"},
            {"role": "user", "content": "task"},
            {"role": "user", "content": [{"type": "input_text", "text": "observation"}]},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"function": {"name": "act", "arguments": '{"x": 1}'}}],
            },
            {"role": "tool", "content": "moved"},
            {"role": "assistant", "content": "done\n"},
        ]
    )
    value["tools"] = [{"type": "function", "function": {"name": "act"}}]
    result = sharegpt(value, tmp_path)
    assert result["system"] == "Use tools"
    assert result["conversations"] == [
        {"from": "human", "value": "task\nobservation"},
        {"from": "function_call", "value": '{"name": "act", "arguments": {"x": 1}}'},
        {"from": "observation", "value": "moved"},
        {"from": "gpt", "value": "done\n"},
    ]
    assert json.loads(result["tools"]) == value["tools"]
    value["training"]["eligible"] = False
    with pytest.raises(ValueError, match="Incomplete"):
        sharegpt(value, tmp_path)


def test_rejects_placeholder_mismatch_or_unrepresentable_roles(tmp_path):
    with pytest.raises(ValueError, match="placeholders"):
        sharegpt(
            sample(
                [{"role": "user", "content": "<image>"}, {"role": "assistant", "content": "answer"}]
            ),
            tmp_path,
        )
    with pytest.raises(ValueError, match="alternating"):
        sharegpt(
            sample(
                [
                    {"role": "assistant", "content": "history"},
                    {"role": "user", "content": "input"},
                    {"role": "assistant", "content": "target"},
                ]
            ),
            tmp_path,
        )


def test_current_export_is_idempotent_and_preserves_raw_interactions(tmp_path):
    from openrsi.core.recording import record_evidence
    from openrsi.evaluation.records.dataset_paths import collection_directory, dataset_directory

    run = ExperimentRecorder(tmp_path / "run", config={"recording": {"primary": "interactions"}})
    ep = run.episode()
    image = tmp_path / "input.png"
    Image.fromarray(np.full((4, 4, 3), 90, dtype=np.uint8)).save(image)

    def invoke():
        record_evidence(
            "llm",
            "request.submitted",
            prompt="look",
            images=[str(image)],
            schema={"type": "object"},
        )
        record_evidence("llm", "response.received", body={"raw_text": '{"a":1}\n'})
        return {"answer": "adapter"}

    ep.call("llm", "generate", invoke, {})
    ep.finish("completed", verdict={"success": False})
    run.finish("completed")
    run.close()
    raw = {p: p.read_bytes() for p in ep.directory.rglob("*.json")}
    result = finalize_with_runtime(run.root)["episode_000"]
    assert result["llm_samples"] == 1 and result["excluded_llm_samples"] == 0
    assert result["robot"] == []
    assert {p: p.read_bytes() for p in raw} == raw
    exported = json.loads((dataset_directory(run.root) / result["llm_file"]).read_text())[0]
    assert exported["conversations"][-1]["value"] == '{"a":1}\n'
    assert exported["conversations"][0]["value"] == "look\n<image>"
    assert (collection_directory(run.root) / exported["images"][0]).is_file()
    assert "response_format" in exported["system"]
    assert finalize_with_runtime(run.root)["episode_000"] == result


def test_tool_feedback_then_sensor_input_is_one_sharegpt_input_group(tmp_path):
    value = sample(
        [
            {"role": "user", "content": "Lift the object"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"function": {"name": "move_eef", "arguments": '{"left_z": 0.4}'}}],
            },
            {"role": "tool", "content": "Accepted."},
            {"role": "user", "content": "Measured left_z=0.4; object still on table."},
            {"role": "assistant", "content": "Close the gripper first."},
        ]
    )
    output = sharegpt(value, tmp_path)
    assert [turn["from"] for turn in output["conversations"]] == [
        "human",
        "function_call",
        "observation",
        "gpt",
    ]
    assert output["conversations"][2]["value"] == (
        "Accepted.\n\n[user]\nMeasured left_z=0.4; object still on table."
    )
    assert value["messages"][3]["role"] == "user"  # Source interaction is untouched.
