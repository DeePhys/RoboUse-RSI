"""Associate executed controls with observed model-to-policy instructions.

This module reads causal call identities, never wall-clock proximity or a guessed
caption. Unknown/unsupported evidence stays in the exclusion index. It does not
claim that executing a command fulfilled the command's semantic goal.
"""

import json
from collections import defaultdict

from robouse_rsi.runtime.datasets.dialogues import dialogue

FORMAT = "policy-instruction-alignment-v1"


def _tool_calls(message):
    """Read tools from the current observed answer, not from prompt/history text."""
    calls = []
    for item in message.get("tool_calls") or []:
        if not isinstance(item, dict) or not isinstance(item.get("function"), dict):
            continue
        function = item["function"]
        args = function.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                continue
        if isinstance(args, dict) and (
            function.get("name") == "act"
            or (
                args.get("kind") == "call"
                and isinstance(args.get("calls"), list)
                and args.get("result") is None
            )
        ):
            calls.extend(args["calls"] if isinstance(args.get("calls"), list) else [])
        else:
            calls.append({"name": function.get("name"), "arguments": args})
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and item.get("type") in {"text", "output_text"}
        )
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except ValueError:
            content = None
    if isinstance(content, dict):
        calls.extend(content["calls"] if isinstance(content.get("calls"), list) else [])
        if isinstance(content.get("decision"), dict):
            calls.append(content["decision"])
        if content.get("name") and "arguments" in content:
            calls.append(content)
    return [c for c in calls if isinstance(c, dict) and isinstance(c.get("arguments"), dict)]


def align_instructions(frames, rows, outcome, *, allow_partial=False):
    """Return labelled frames + portable provenance; ambiguous frames are excluded.

    Supported evidence: observed LLM response -> policy.run -> predict_actions
    and execute -> robot.transition. Other hosts can emit this same contract;
    arbitrary shell commands and global benchmark instructions are not relabelled.
    """
    grouped = defaultdict(list)
    for row in rows:
        if row.get("operation_id"):
            grouped[row["operation_id"]].append(row)
    starts = {
        op: next((r for r in group if r["event"] == "call.started"), None)
        for op, group in grouped.items()
    }
    starts = {op: r for op, r in starts.items() if r}
    ends = {
        op: next(
            (r for r in reversed(group) if r["event"] in {"call.completed", "call.failed"}), None
        )
        for op, group in grouped.items()
    }
    delegates = {
        op: r
        for op, r in starts.items()
        if r["category"] == "runtime"
        and r["data"].get("operation") in {"policy.run", "policy.delegate"}
    }

    def ancestor(op):
        seen = set()
        while op and op not in seen:
            if op in delegates:
                return op
            seen.add(op)
            op = starts.get(op, {}).get("parent_operation_id")
        return None

    teachers = defaultdict(list)
    for op, start in starts.items():
        if start["category"] != "llm" or not start.get("parent_operation_id"):
            continue
        sample = dialogue(grouped[op], outcome)
        if (
            sample
            and sample["metadata"]["status"] == "completed"
            and sample["training"]["target_provenance"] == "provider_response"
            and sample["training"]["target_message_index"] is not None
        ):
            teachers[start["parent_operation_id"]].append(
                (op, sample, _tool_calls(sample["messages"][-1]))
            )
    predictions = defaultdict(list)
    for op, start in starts.items():
        if start["category"] == "policy" and start["data"].get("operation") == "predict_actions":
            parent = ancestor(start.get("parent_operation_id"))
            if parent:
                predictions[parent].append((op, start, ends.get(op)))
    by_sequence = {r["sequence"]: r for r in rows}
    provenance = {}
    reasons = {}
    for op, start in delegates.items():
        request = start["data"].get("input_ref") or {}
        instruction = request.get("instruction") if isinstance(request, dict) else None
        end = ends.get(op)
        if not isinstance(instruction, str) or not instruction.strip():
            reasons[op] = "missing_delegated_instruction"
            continue
        if (not end or end["event"] != "call.completed") and not allow_partial:
            reasons[op] = "delegation_not_completed"
            continue
        boundary = end["sequence"] if end else max(r["sequence"] for r in rows) + 1
        # Python delegation is accepted only under the actual executed cell,
        # whose source must match the observed model answer. The instruction is
        # its evaluated argument, not a caption guessed from source code.
        code_start = starts.get(start.get("parent_operation_id"), {})
        delegated = start["data"].get("operation") == "policy.delegate"
        code_mode = delegated and start["data"].get("instruction_source") == "model_code"
        skill_mode = delegated and not code_mode
        decision_id = start.get("parent_operation_id")
        if code_mode:
            if (
                code_start.get("category") != "runtime"
                or code_start.get("data", {}).get("operation") != "python"
                or start["data"].get("instruction_source") != "model_code"
            ):
                reasons[op] = "missing_model_code_execution"
                continue
            decision_id = code_start.get("parent_operation_id")
        if skill_mode:
            if (
                code_start.get("category") != "runtime"
                or code_start.get("data", {}).get("operation") != start["data"].get("primitive")
                or start["data"].get("instruction_source") != "model_tool_argument"
            ):
                reasons[op] = "missing_model_tool_execution"
                continue
            decision_id = code_start.get("parent_operation_id")
        matches = []
        for teacher_op, sample, calls in teachers.get(decision_id, []):
            teacher_end = ends.get(teacher_op)
            if not teacher_end or teacher_end["sequence"] >= start["sequence"]:
                continue
            for call in calls:
                args = call["arguments"]
                if code_mode:
                    matches_instruction = (
                        call.get("name") == "python"
                        and args == code_start["data"].get("input_ref")
                        and teacher_end["sequence"] < code_start["sequence"] < start["sequence"]
                    )
                elif not delegated:
                    matches_instruction = (
                        call.get("name") == "policy.run"
                        and args.get("instruction") == instruction
                        and args.get("policy") == request.get("policy")
                    )
                else:
                    matches_instruction = (
                        call.get("name") == start["data"].get("primitive")
                        and args == code_start["data"].get("input_ref")
                        and args.get("prompt") == instruction
                        and teacher_end["sequence"] < code_start["sequence"] < start["sequence"]
                    )
                if matches_instruction:
                    matches.append((teacher_op, sample))
        if len(matches) != 1:
            reasons[op] = "missing_or_ambiguous_model_instruction"
            continue
        predicted = predictions.get(op, [])
        if allow_partial:
            # The caller has already retained only complete executed chunks.
            predicted = [p for p in predicted if p[2] and p[2]["event"] == "call.completed"]
        if not predicted:
            reasons[op] = "no_policy_input_evidence"
            continue
        if any(
            not finish
            or finish["event"] != "call.completed"
            or not isinstance(p["data"].get("input_ref"), dict)
            or p["data"]["input_ref"].get("instruction") != instruction
            or p["sequence"] <= start["sequence"]
            or finish["sequence"] >= boundary
            for _, p, finish in predicted
        ):
            reasons[op] = "policy_input_mismatch_or_incomplete"
            continue
        teacher_op, sample = matches[0]
        response = (end or {}).get("data", {}).get("output_ref")
        response = response if isinstance(response, dict) else {}
        provenance[op] = {
            "instruction": instruction,
            "policy": request.get("policy"),
            "delegation_operation_id": op,
            "delegation_status": (end or {}).get("event", "incomplete"),
            "execution_boundary_sequence": boundary,
            "decision_id": decision_id,
            "instruction_source": "model_code" if code_mode else "model_tool_argument",
            "code_operation_id": code_start.get("operation_id") if code_mode else None,
            "tool_operation_id": code_start.get("operation_id") if skill_mode else None,
            "teacher_operation_id": teacher_op,
            "teacher_model": sample["metadata"].get("model"),
            "teacher_role": sample["metadata"].get("role"),
            "teacher_response_event_ids": [
                r["event_id"] for r in grouped[teacher_op] if r["event"] == "response.received"
            ],
            "policy_prediction_operation_ids": [p[0] for p in predicted],
            "requested_max_steps": request.get("max_steps"),
            "executed_steps": response.get("executed_steps"),
            "stop_reason": (response.get("data") or {}).get("stop_reason"),
            "episode_task": outcome.get("task"),
            "subtask_success": None,
            "quality": "executed_not_semantically_verified",
        }
    labelled = []
    excluded = []
    for frame in frames:
        row = by_sequence.get(frame["sequence"], {})
        operation = row.get("operation_id")
        op = ancestor(operation) or ancestor(row.get("parent_operation_id"))
        reason = reasons.get(op)
        if op not in provenance:
            reason = reason or "no_policy_delegation"
        else:
            start, end = starts.get(operation), ends.get(operation)
            receipt = (end or {}).get("data", {}).get("output_ref")
            if (
                not start
                or start["category"] != "benchmark"
                or start["data"].get("operation") != "execute"
                or not end
                or end["event"] != "call.completed"
                or not isinstance(receipt, dict)
                or not isinstance(receipt.get("executed"), (int, float))
                or receipt["executed"] <= 0
                or not starts[op]["sequence"]
                < start["sequence"]
                < frame["sequence"]
                < end["sequence"]
                < provenance[op]["execution_boundary_sequence"]
                or not any(
                    pend
                    and pend["event"] == "call.completed"
                    and pend["sequence"] < start["sequence"]
                    for _, _, pend in predictions[op]
                )
            ):
                reason = "missing_execution_call_evidence"
        if reason:
            excluded.append(
                {
                    "source_event_sequence": frame["sequence"],
                    "control_step": frame["control_step"],
                    "reason": reason,
                }
            )
        else:
            labelled.append(
                {**frame, "instruction_id": op, "instruction": provenance[op]["instruction"]}
            )
    report = {
        "format": FORMAT,
        "candidate_frames": len(frames),
        "retained_frames": len(labelled),
        "excluded": excluded,
        "delegations": [
            {"operation_id": op, "excluded_reason": reasons.get(op), **provenance.get(op, {})}
            for op in delegates
        ],
        "rule": "observed_model_instruction_and_policy_input_with_causal_execution_v1",
    }
    return labelled, provenance, report
