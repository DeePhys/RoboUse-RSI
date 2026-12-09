import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from robouse_rsi.evaluation.records.live import contained
from robouse_rsi.evaluation.records.training_records import dataset_cell

OPERATIONS = {
    "python": "Execute Python cell",
    "python.execute": "Execute Python control code",
    "knowledge.read": "Read skills & lessons",
    "knowledge.write": "Save skills & lessons",
    "knowledge.freeze": "Freeze transferable knowledge",
    "shell.command": "Execute robot shell command",
    "robot.frame": "Robot training frame",
    "observe": "Get scene observation",
    "execute": "Execute robot action",
    "execute_motion": "Execute planned motion",
    "episode_done": "Check episode status",
    "result": "Read task outcome",
    "action_schema": "Read action schema",
    "execution_trace": "Read execution trace",
    "view_env_state": "Inspect scene & robot state",
    "back_project": "Back-project image coordinates",
    "move_to": "Move robot arm",
    "set_gripper": "Control gripper",
    "stabilize": "Stabilize target",
    "place_in_bin": "Place object",
    "pi0_pick": "VLA grasp",
    "policy.run": "Delegate subtask to VLA",
    "segment": "Segment target",
    "read_text_file": "Read experience file",
    "write_text_file": "Save experience file",
    "list_dir": "Browse experience directory",
    "memory.inspect": "Inspect execution memory",
    "agent.decide": "Plan next action",
    "predict_actions": "Predict action sequence",
    "predict_action": "Predict action sequence",
    "get_action": "Get policy action",
    "update_obs": "Update policy observation",
    "finish": "End model session",
    "screen": "Screen execution risk",
    "judge": "Evaluate intervention",
    "execute_plan": "Execute intervention plan",
}
EVENTS = {
    "code_policy.cell": "Python cell execution",
    "code_policy.primitives": "Cell primitive trace",
    "tool_results": "Execution feedback to model",
    "code_dialogue.assistant": "Model-generated control code",
    "robot.transition": "Robot control step",
    "robot_cells.measure": "Image geometry measurement",
    "robot_cells.goto": "Move to target pose",
    "memory.images_trimmed": "Trim model image context",
    "shell.session.started": "Shell model session started",
    "shell.session.completed": "Shell model session ended",
    "method.configured": "Workflow configured",
    "method.profile": "Task tools & prompts recorded",
    "method.finished": "Workflow finished",
    "method.failed": "Workflow error",
    "code_dialogue.tool": "Python execution feedback",
    "code_dialogue.request": "Prepare Python decision request",
    "code_dialogue.response": "Python decision received",
    "code_policy.capture": "Initial observations & task prompt",
    "code_policy.dependencies": "Policy dependency versions",
    "code_policy.result": "Python policy process ended",
    "motion.planned": "Robot motion planned",
    "motion.configured": "Motion planner configured",
    "motion.stopped": "Motion planning stopped",
    "motion.summary": "Motion execution summary",
    "motion.failed": "Motion planning failed",
    "memory.selected": "Select context memory",
    "memory.appended": "Append execution memory",
    "memory.finalized": "Save execution memory",
    "episode.started": "Trajectory started",
    "capabilities.registered": "Available tools registered",
    "experience.snapshot": "Experience snapshot",
    "media.created": "Trajectory recording saved",
    "media.unavailable": "Recording unavailable",
    "result.normalized": "Experiment outcome recorded",
    "execution.failed": "Experiment execution error",
    "request.submitted": "Model input submitted",
    "response.received": "Model response received",
    "observation.presented": "Observation images prepared",
    "observation.received": "Scene observation received",
    "intervention.requested": "Intervention requested",
    "policy_window": "Policy execution window",
    "screen": "Execution risk screening",
    "judgment": "Intervention judgment",
    "repair": "Execute repair",
    "verification": "Verify repair",
    "step": "Environment control step",
}
ROLES = {
    "verifier": "Verification",
    "coder": "Code planner",
    "operator": "Planner",
    "planner": "Planner",
    "screen": "Screener",
    "judge": "Judge",
    "expert": "Expert",
    "vla": "VLA",
    "policy": "Policy",
    "executor": "Executor",
    "environment": "Environment",
    "primitives": "Primitives",
    "supervisor": "Supervisor",
    "repair": "Intervention",
}


def _clip_preview(text, limit=280):
    if not isinstance(text, str):
        return ""
    cleaned = re.sub(r"\n{3,}", "\n\n", text.strip())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _extract_message_text(content):
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        image_count = 0
        for item in content:
            if isinstance(item, str):
                if item.strip():
                    parts.append(item.strip())
            elif isinstance(item, dict):
                kind = item.get("type")
                if kind in {"text", "input_text", "output_text"} and isinstance(
                    item.get("text"), str
                ):
                    text = item["text"].strip()
                    if text:
                        parts.append(text)
                elif kind in {"image", "image_url", "input_image"}:
                    image_count += 1
        joined = "\n".join(parts).strip()
        if not joined and image_count:
            return f"[{image_count} image{'s' if image_count != 1 else ''}]"
        return joined
    if isinstance(content, dict) and isinstance(content.get("text"), str):
        return content["text"].strip()
    return ""


def _extract_prompt_preview(incoming):
    if not isinstance(incoming, dict):
        return [], ""
    system_text = ""
    user_texts = []
    messages = incoming.get("messages", incoming.get("input"))
    if isinstance(messages, list):
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            role = str(msg.get("role", "")).lower()
            text = _extract_message_text(msg.get("content"))
            if not text:
                continue
            if role in {"system", "developer"} and not system_text:
                system_text = text
            elif role == "user":
                user_texts.append(text)
    if not system_text:
        for key in ("system", "system_prompt", "instructions"):
            val = _extract_message_text(incoming.get(key))
            if val:
                system_text = val
                break
    if isinstance(messages, str) and messages.strip():
        user_texts.append(messages.strip())
    user_text = ""
    if user_texts:
        # Prefer the latest user turn when multi-turn, falling back to the initial task prompt
        # if the latest user turn is only picture captions.
        latest = user_texts[-1]
        non_caption_lines = [
            line for line in latest.splitlines() if not re.match(r"^\s*\[picture\b", line, re.I)
        ]
        user_text = latest if any(line.strip() for line in non_caption_lines) else user_texts[0]
    else:
        for key in ("user_prompt", "prompt", "instruction", "text_prompt"):
            val = _extract_message_text(incoming.get(key))
            if val:
                user_text = val
                break
    prompts = []
    if system_text:
        prompts.append({"label": "System Prompt", "text": _clip_preview(system_text, 300)})
    if user_text:
        prompts.append({"label": "User Prompt", "text": _clip_preview(user_text, 320)})
    first_line = ""
    if user_text:
        first_line = next((line.strip() for line in user_text.splitlines() if line.strip()), "")
    elif system_text:
        first_line = next((line.strip() for line in system_text.splitlines() if line.strip()), "")
    return prompts, _clip_preview(first_line, 220)


def _extract_output_preview(output):
    if isinstance(output, str):
        return _clip_preview(output, 220)
    if not isinstance(output, dict):
        return ""
    choices = output.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        message = choices[0].get("message")
        if isinstance(message, dict):
            text = _extract_message_text(message.get("content"))
            tool_calls = message.get("tool_calls")
            parts = []
            if text:
                parts.append(_clip_preview(text, 180))
            if isinstance(tool_calls, list) and tool_calls:
                calls = []
                for tc in tool_calls[:3]:
                    fn = tc.get("function") if isinstance(tc, dict) else None
                    if isinstance(fn, dict) and fn.get("name"):
                        args = str(fn.get("arguments", "")).strip()
                        calls.append(
                            f"{fn['name']}({_clip_preview(args, 100)})" if args else fn["name"]
                        )
                if calls:
                    parts.append("Tool call: " + "; ".join(calls))
            if parts:
                return _clip_preview(" · ".join(parts), 260)
    items = output.get("output")
    if isinstance(items, list):
        parts = []
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "message":
                parts.append(_extract_message_text(item.get("content")))
            elif item.get("type") == "function_call" and isinstance(item.get("name"), str):
                args = _clip_preview(item.get("arguments"), 100)
                parts.append(f"Tool call: {item['name']}({args})")
        if any(parts):
            return _clip_preview(" · ".join(filter(None, parts)), 260)
    for key in ("answer", "text", "output_text", "message", "summary"):
        val = output.get(key)
        if isinstance(val, str) and val.strip():
            return _clip_preview(val, 220)
    return ""


class EventPresentation:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.read = lru_cache(maxsize=16)(self._read)

    def _read(self, name, digest):
        path = contained(self.root, name)
        if not path.is_relative_to(self.root / "artifacts"):
            raise ValueError("Preview reference leaves artifacts")
        with path.open("rb") as stream:
            raw = stream.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError("Preview exceeds 4 MiB")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Preview digest mismatch")
        return json.loads(raw) if path.suffix == ".json" else raw.decode()

    def value(self, ref):
        if isinstance(ref, dict) and "robot_ref" in ref:
            if ref.get("feature", "").startswith("observation.images."):
                return ref
            return dataset_cell(self.root, ref)
        if isinstance(ref, dict) and any(
            isinstance(v, dict) and "robot_ref" in v for v in ref.values()
        ):
            return {k: self.value(v) for k, v in ref.items()}
        if isinstance(ref, dict) and ref.get("encoding") in {"json", "text"}:
            if ref.get("encoding") == "text" and "source_ref" in ref:
                return self.value(ref["source_ref"])
            return self.read(ref["artifact_ref"], ref["sha256"])
        return ref

    def images(self, value):
        found = []
        seen = set()
        budget = [500]

        def visit(item, label="Image", depth=0):
            budget[0] -= 1
            if budget[0] < 0 or depth > 9 or len(found) >= 12:
                return
            if isinstance(item, dict):
                if "robot_ref" in item:
                    if item.get("feature", "").startswith("observation.images."):
                        key = (item["robot_ref"], item["frame"], item["feature"])
                        if key not in seen:
                            seen.add(key)
                            found.append({"reference": item, "label": label, "encoding": "lerobot"})
                    return
                if item.get("type") == "image" and isinstance(item.get("data"), dict):
                    reference = item["data"]
                    if reference.get("artifact_ref"):
                        transport = "raster" if reference.get("encoding") == "base64" else "base64"
                        add(reference, f"Image {len(found) + 1}", transport)
                        return
                if item.get("artifact_ref"):
                    path = item["artifact_ref"]
                    if Path(path).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} or str(
                        item.get("header", "")
                    ).startswith(("data:image/png;", "data:image/jpeg;", "data:image/webp;")):
                        add(item, label, "raster")
                    # Only the explicit input/output roots are unwrapped; no history traversal.
                    return
                for key, child in item.items():
                    if key not in {"history", "memory", "trace", "settings", "schema", "tools"}:
                        visit(child, key if not key.isdigit() else label, depth + 1)
            elif isinstance(item, list):
                for i, child in enumerate(item[:32]):
                    visit(child, f"{label} {i + 1}", depth + 1)

        def add(ref, label, encoding):
            key = (ref["artifact_ref"], encoding)
            if key not in seen:
                seen.add(key)
                found.append({"reference": ref, "label": label, "encoding": encoding})

        visit(value)
        return found

    def describe(self, row):
        d, category = row["data"], row["category"]
        op, event = d.get("operation"), row["event"]
        title = OPERATIONS.get(op, EVENTS.get(event, op or event))
        summary, status = (
            "",
            {"call.started": "Started", "call.completed": "Returned", "call.failed": "Failed"}.get(
                event, "Record"
            ),
        )
        output = self.value(d.get("output_ref"))
        incoming = self.value(d.get("input_ref"))
        model = d.get("model") or d.get("settings", {}).get("model")
        content = None
        if event == "code_policy.primitives":
            content = {**d, "calls": self.value(d.get("calls"))}
        if op == "reset":
            title = "Policy state reset" if category == "policy" else "Reset simulation scene"
            summary = (
                "Clear policy state for the next prediction. Simulation state is preserved."
                if category == "policy"
                else "Initialize the environment for this task"
            )
        elif category == "llm" and op == "next":
            title = "LLM planning next action" if event == "call.started" else "Plan received"
            summary = "Awaiting model tool requests or a final response"
            if isinstance(output, dict) and output.get("kind") == "call":
                tool = output.get("name", "Tool")
                title = "Tool request · " + OPERATIONS.get(tool, tool)
                summary = "The model requested a tool call. Execution results appear in the subsequent tool feedback."
            elif isinstance(output, dict) and output.get("kind") == "error":
                title, status = "Model session error", "Failed"
        elif category == "llm" and op == "generate":
            title = {
                "screen": "LLM risk screening",
                "judge": "LLM intervention judgment",
                "expert": "LLM expert judgment",
            }.get(row.get("role"), "LLM decision")
        elif event == "sdk.event":
            method = d.get("method", "")
            payload = d.get("payload", {})
            item = payload.get("item", {})
            kind = item.get("type")
            if method == "thread/tokenUsage/updated":
                title = "Model token usage updated"
                usage = payload.get("token_usage", {}).get("total", {})
                summary = (
                    f"Total input {usage.get('input_tokens', '—'):,} · Output {usage.get('output_tokens', '—'):,} tokens"
                    if all(isinstance(usage.get(k), int) for k in ("input_tokens", "output_tokens"))
                    else "Token usage reported by the model"
                )
                content = usage
            elif method == "turn/completed":
                title = "Model session turn ended"
                terminal = payload.get("turn", {}).get("status")
                status = {
                    "interrupted": "Interrupted",
                    "completed": "Completed",
                    "failed": "Failed",
                }.get(terminal, "Finished")
                summary = "Session status and benchmark task outcomes are recorded independently."
            elif kind == "mcpToolCall":
                tool = item.get("tool", "Tool")
                title = "Tool feedback · " + OPERATIONS.get(tool, tool)
                status = (
                    "Failed" if item.get("error") or item.get("status") == "failed" else "Returned"
                )
                summary = "Execution feedback returned to the model"
                content = {
                    "arguments": item.get("arguments"),
                    "result": item.get("result"),
                    "error": item.get("error"),
                }
            elif kind == "agentMessage":
                title, content = "Model notes", self.value(item.get("text"))
                summary = (
                    content[:220] if isinstance(content, str) else "Text returned by the model"
                )
            elif kind == "userMessage":
                title, summary, content = (
                    "Task context received by model",
                    "Input submitted for this session turn",
                    item.get("content"),
                )
            elif kind == "reasoning":
                title, content = "Model reasoning status", item.get("summary")
                summary = (
                    "No public reasoning summary provided by the SDK"
                    if not content
                    else "Public model reasoning summary"
                )
            else:
                title, summary = (
                    "Model session update",
                    "Unrecognized SDK notification. See developer details for the source type.",
                )
        if op in {"predict_actions", "predict_action", "get_action"} and isinstance(output, list):
            summary = f"{len(output)} predicted actions. Executed steps are determined by environment receipts."
        preview_input = (
            self.value(d.get("body")) if event == "request.submitted" and "body" in d else incoming
        )
        preview_output = (
            self.value(d.get("body")) if event == "response.received" and "body" in d else output
        )
        prompts, input_summary = _extract_prompt_preview(preview_input)
        output_summary = _extract_output_preview(preview_output)
        if isinstance(incoming, dict) and not summary:
            summary = str(
                incoming.get("instruction")
                or incoming.get("path")
                or incoming.get("text_prompt")
                or ""
            )[:220]
        if not summary:
            summary = output_summary or input_summary
        step = None
        if isinstance(output, dict):
            step = output.get("step", output.get("final_step"))
            if "executed" in output:
                summary = f"Requested {output.get('requested', '—')} steps; executed {output['executed']} steps"
        if step is None:
            step = d.get("step", d.get("step_count"))
        if event == "call.failed":
            summary = d.get("error_type", "Call failed. See details for the cause.")
        if not summary and isinstance(d.get("reason"), str):
            summary = d["reason"][:220]
        if output is not None:
            image_value = output
        elif incoming is not None:
            image_value = incoming
        else:
            image_value = d
        if category == "benchmark" and event == "observation.received":
            record = self.value(d.get("record"))
            if isinstance(record, dict):
                step = record.get("step")
                image_value = record
        if category == "benchmark" and event == "robot.transition":
            record = self.value(d.get("next_observation"))
            if isinstance(record, dict):
                step = record.get("step")
                image_value = record
        images = self.images(image_value)
        observation = (
            category == "benchmark"
            and (
                (op == "observe" and event == "call.completed" and step is not None)
                or event in {"observation.received", "robot.frame", "robot.transition"}
            )
            and bool(images)
        )
        extra = {}
        scene_records = ()
        if category == "benchmark" and event == "robot.transition":
            scene_records = (("before", d.get("observation")), ("after", d.get("next_observation")))
        elif category == "runtime" and event == "memory.selected":
            scene_records = (("current", d.get("observation")),)
        elif category == "runtime" and event == "memory.appended":
            interaction = self.value(d.get("interaction"))
            if isinstance(interaction, dict):
                scene_records = (
                    ("before", interaction.get("before")),
                    ("after", interaction.get("after")),
                )
        if scene_records:
            extra["observations"] = []
            for phase, ref in scene_records:
                record = self.value(ref)
                if isinstance(record, dict) and record.get("step") is not None:
                    extra["observations"].append(
                        {
                            "step": record["step"],
                            "images": self.images(record),
                            "phase": phase,
                        }
                    )
        if event == "code_policy.cell":
            requested = self.value(d.get("requested_images"))
            extra["cell"] = {
                "number": d.get("number"),
                "code": self.value(d.get("code")),
                "before": d.get("step_before"),
                "after": d.get("step_after"),
                "stdout": self.value(d.get("output")),
                "error": self.value(d.get("error")),
                "stopped": d.get("stopped"),
                "restarted": d.get("restarted"),
                "calls": self.value(d.get("calls")),
                "images": self.images(requested),
                "image_count": len(requested) if isinstance(requested, list) else None,
                "images_known": "requested_images" in d,
                "image_kind": "requested",
            }
        if event == "tool_results":
            receipt = self.value(d.get("record"))
            if isinstance(receipt, dict):
                extra["cell_receipt"] = {
                    "call_id": receipt.get("call_id"),
                    "number": receipt.get("cell"),
                }
                result = self.value(receipt.get("output"))
                source = self.value(receipt.get("input"))
                if (
                    receipt.get("tool") == "python"
                    and isinstance(result, dict)
                    and isinstance(source, dict)
                ):
                    returned = self.value(receipt.get("returned_images"))
                    extra["cell"] = {
                        "number": result.get("cell"),
                        "code": self.value(source.get("code")),
                        "stdout": self.value(result.get("stdout")),
                        "stderr": self.value(result.get("stderr")),
                        "error": self.value(result.get("exception")),
                        "value": self.value(result.get("value")),
                        "stopped": result.get("episode_finished"),
                        "call_id": receipt.get("call_id"),
                        "images": self.images(returned),
                        "image_count": len(returned) if isinstance(returned, list) else None,
                        "images_known": "returned_images" in receipt,
                        "image_kind": "returned",
                    }
        if prompts:
            extra["prompts"] = prompts
        if input_summary:
            extra["input_summary"] = input_summary
        if output_summary:
            extra["output_summary"] = output_summary
        return {
            **extra,
            "title": title,
            "summary": summary,
            "status": status,
            "role": ROLES.get(row.get("role"), row.get("role")),
            "model": model,
            "step": step,
            "images": images,
            "observation": observation,
            "content": content,
        }
