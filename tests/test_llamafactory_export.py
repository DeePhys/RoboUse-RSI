"""LLaMA-Factory schema, loss target, and source-preserving export."""

import json

import numpy as np
import pytest
from PIL import Image

from robouse_rsi.runtime.datasets.llamafactory import sharegpt
from robouse_rsi.runtime.datasets.recording import finalize_with_runtime
from robouse_rsi.runtime.recording import ExperimentRecorder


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
    from robouse_rsi.core.recording import record_evidence
    from robouse_rsi.evaluation.records.dataset_paths import collection_directory, dataset_directory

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


def test_responses_history_and_mixed_target_are_public_sharegpt_turns(tmp_path):
    from robouse_rsi.runtime.datasets.dialogues import dialogue

    hidden = {"type": "reasoning", "encrypted_content": "private-state"}
    call = {"type": "function_call", "call_id": "a", "name": "move", "arguments": '{"x": 1}'}
    tool = {"type": "function", "name": "move", "parameters": {"type": "object"}}
    request = {
        "input": [
            {"role": "user", "content": "look"},
            hidden,
            {"role": "assistant", "content": "I will move."},
            call,
            {"type": "function_call_output", "call_id": "a", "output": "done"},
        ],
        "tools": [tool],
    }
    response = {
        "object": "response",
        "status": "completed",
        "output": [
            hidden,
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Moving again."}],
            },
            {**call, "call_id": "b"},
        ],
    }
    rows = [
        {
            "event": event,
            "category": "llm",
            "run_id": "run",
            "episode_id": "ep",
            "operation_id": "decision",
            "sequence": sequence,
            "data": {"body": body},
        }
        for sequence, (event, body) in enumerate(
            [("request.submitted", request), ("response.received", response)]
        )
    ]
    sample = dialogue(rows, {})
    exported = sharegpt(sample, tmp_path)
    assert [t["from"] for t in exported["conversations"]] == ["human", "gpt", "observation", "gpt"]
    suffix = '\n<tool_call>\n{"name": "move", "arguments": {"x": 1}}\n</tool_call>'
    assert exported["conversations"][1]["value"] == "I will move." + suffix
    assert exported["conversations"][-1]["value"] == "Moving again." + suffix
    assert "private-state" not in json.dumps(exported)
    assert sample["training"]["omitted_input_reasoning_items"] == 1
    assert json.loads(exported["tools"])[0]["function"]["name"] == "move"
    # Tool-only outputs still use the native function_call tag.
    response["output"] = [hidden, call]
    assert sharegpt(dialogue(rows, {}), tmp_path)["conversations"][-1]["from"] == "function_call"
    response["output"] = [hidden]
    assert not dialogue(rows, {})["training"]["eligible"]
    request["input"].append({"type": "unsupported_item"})
    assert not dialogue(rows, {})["training"]["eligible"]
