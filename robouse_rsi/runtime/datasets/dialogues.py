"""Training conversations from observed requests; adapter output is not model text."""

from copy import deepcopy

FORMAT = "vlm-dialogue-v1"


def _messages(request, *, public_responses=False):
    if not isinstance(request, dict):
        return [], {}, False
    if "system" in request and "messages" in request:
        from robouse_rsi.evaluation.records.model_messages import anthropic_request

        converted = anthropic_request(request)
        return (*converted, True) if converted is not None else ([], {}, False)
    # CLI receives one prompt plus ordered image attachments, not the adapter's
    # pre-serialization message list. Preserve that actual training input.
    if "prompt" in request:
        content = [{"type": "text", "text": request["prompt"]}]
        content.extend({"type": "image", "image": image} for image in request.get("images", []))
        return (
            [{"role": "user", "content": content}],
            {"response_format": request.get("schema")},
            True,
        )
    incoming = request.get("messages", request.get("input"))
    if isinstance(incoming, str):
        incoming = [{"role": "user", "content": incoming}]
    if not isinstance(incoming, list):
        return [], {}, False
    messages = []
    if request.get("instructions"):
        messages.append({"role": "system", "content": request["instructions"]})
    for item in incoming:
        if not isinstance(item, dict):
            return [], {}, False
        if public_responses and item.get("type") == "reasoning":
            # Responses transport replays private state. ShareGPT covers public turns.
            continue
        if item.get("type") == "function_call":
            call = {
                "id": item.get("call_id"),
                "type": "function",
                "function": {"name": item["name"], "arguments": item["arguments"]},
            }
            if public_responses and messages and messages[-1].get("role") == "assistant":
                messages[-1].setdefault("tool_calls", []).append(call)
            else:
                messages.append({"role": "assistant", "content": None, "tool_calls": [call]})
        elif item.get("type") == "function_call_output":
            messages.append(
                {"role": "tool", "tool_call_id": item.get("call_id"), "content": item["output"]}
            )
        elif "role" in item:
            messages.append(deepcopy(item))
        else:
            # Do not silently drop opaque reasoning/context items.
            return [], {}, False
    options = {
        k: deepcopy(request[k])
        for k in ("tools", "tool_choice", "response_format", "text")
        if k in request
    }
    if public_responses and "tools" in options:
        # Responses declares function properties inline; LLaMA-Factory expects
        # the Chat Completions function wrapper for a typed tool definition.
        options["tools"] = [
            {"type": "function", "function": {k: v for k, v in t.items() if k != "type"}}
            if t.get("type") == "function" and "name" in t
            else t
            for t in options["tools"]
        ]
    return messages, options, True


def _answer(value):
    if not isinstance(value, dict):
        return {"role": "assistant", "content": value}
    if isinstance(value.get("raw_text"), str):
        return {"role": "assistant", "content": value["raw_text"]}
    if value.get("choices"):
        return deepcopy(value["choices"][0]["message"])
    if value.get("role") == "assistant":
        return deepcopy(value)
    content, calls = [], []
    for item in value.get("output", []):
        if item.get("type") == "message":
            content.extend(item.get("content", []))
        elif item.get("type") == "function_call":
            calls.append(
                {
                    "id": item.get("call_id"),
                    "type": "function",
                    "function": {
                        "name": item["name"],
                        "arguments": item["arguments"],
                    },
                }
            )
    if content or calls:
        return {
            "role": "assistant",
            "content": content or None,
            **({"tool_calls": calls} if calls else {}),
        }
    return {"role": "assistant", "content": value}


def dialogue(rows, outcome):
    starts = [r for r in rows if r["event"] == "call.started"]
    standalone = (
        [r["event"] for r in rows] == ["request.submitted", "response.received"]
        and rows[0].get("category") == rows[1].get("category") == "llm"
        and rows[0].get("operation_id") is not None
        and all(rows[0].get(k) == rows[1].get(k) for k in ("run_id", "episode_id", "operation_id"))
        and isinstance(rows[0]["data"].get("body"), dict)
        and isinstance(rows[1]["data"].get("body"), dict)
        and rows[1]["data"]["body"].get("object") == "response"
    )
    if not standalone and (
        not starts or starts[0]["data"].get("operation") not in {"generate", "next"}
    ):
        return None
    start = rows[0] if standalone else starts[0]
    requests = [r for r in rows if r["event"] == "request.submitted"]
    responses = [r for r in rows if r["event"] == "response.received"]
    ends = [r for r in rows if r["event"] in {"call.completed", "call.failed"}]
    # A local adapter/harness result alone is not evidence of a model exchange.
    # Native sessions expose only their public next()/feedback boundary; keep
    # those partial records with context_complete=False, as before.
    if not requests and not responses and start["data"]["operation"] != "next":
        return None
    request = requests[-1]["data"] if requests else start["data"].get("input_ref")
    if isinstance(request, dict):
        request = request.get("body", request.get("request", request))
    raw = responses[-1]["data"] if responses else None
    provider_body = raw.get("body", raw) if raw else None
    public_responses = (
        isinstance(provider_body, dict)
        and provider_body.get("object") == "response"
        and isinstance(request, dict)
        and isinstance(request.get("input"), list)
    )
    messages, options, complete_context = _messages(request, public_responses=public_responses)
    if not messages:
        # Preserve partial native-session feedback without claiming SDK-internal context.
        messages = [{"role": "user", "content": request}]
    answer = provider_body if responses else ends[-1]["data"].get("output_ref") if ends else None
    provenance = "provider_response" if responses else "adapter_output"
    if (
        provenance == "adapter_output"
        and isinstance(answer, dict)
        and str(answer.get("id", "")).startswith("codex-")
    ):
        # Historical Codex traces saved only a synthesized act() wrapper.
        calls = answer.get("output", [])
        answer = {"raw_text": calls[0]["arguments"]} if calls else None
        provenance = "reconstructed_json_not_verbatim"
    target = len(messages) if answer is not None else None
    if answer is not None:
        messages.append(_answer(answer))
    usage = next(
        (r["data"]["usage"] for r in reversed(rows) if r["data"].get("usage") is not None), None
    )
    state = (
        "completed"
        if ends and ends[-1]["event"] == "call.completed"
        else "failed"
        if ends
        else "incomplete"
    )
    if standalone:
        state = answer.get("status", "incomplete")
        usage = answer.get("usage")
    projection = {}
    visible_target = True
    if public_responses:
        items = provider_body.get("output") or []
        hidden_inputs = sum(
            item.get("type") == "reasoning" for item in request["input"] if isinstance(item, dict)
        )
        projection = {
            "projection": "responses_public_v1",
            "omitted_input_reasoning_items": hidden_inputs,
            "omitted_output_reasoning_items": sum(
                item.get("type") == "reasoning" for item in items
            ),
        }
        # _answer represents text followed by function calls. Reject unsupported
        # provider outputs instead of presenting reordered or private data as a target.
        visible = [item.get("type") for item in items if item.get("type") != "reasoning"]
        visible_target = bool(visible) and all(k in {"message", "function_call"} for k in visible)
        if "function_call" in visible:
            visible_target &= "message" not in visible[visible.index("function_call") :]
        visible_target &= provider_body.get("status") == "completed"
    # Keep only small event headers for UI ordering/causality; no request/output copy.
    headers = [
        {k: v for k, v in r.items() if k != "data"}
        for r in rows
        if r["event"]
        in {
            "call.started",
            "request.submitted",
            "response.received",
            "usage.reported",
            "call.completed",
            "call.failed",
        }
    ]
    return {
        "format": FORMAT,
        "messages": messages,
        **options,
        "training": {
            "target_message_index": target,
            "loss_scope": "target_assistant_only",
            "context_complete": complete_context,
            "context_visibility": "public_messages" if public_responses else "public_request",
            **projection,
            "target_provenance": provenance,
            "eligible": complete_context
            and provenance == "provider_response"
            and state == "completed"
            and visible_target
            and target is not None,
        },
        "metadata": {
            "run_id": start["run_id"],
            "episode_id": start["episode_id"],
            "operation_id": start["operation_id"],
            "role": start.get("role"),
            "operation": "request.submitted" if standalone else start["data"].get("operation"),
            "model": start["data"].get("model")
            or (request.get("model") if isinstance(request, dict) else None),
            "status": state,
            "execution": deepcopy(outcome.get("execution")),
            "error_type": ends[-1]["data"].get("error_type") if ends else None,
            "usage": usage,
            "duration_ms": ends[-1]["data"].get("duration_ms") if ends else None,
            "task": {k: outcome.get("task", {}).get(k) for k in ("success", "score", "source")},
            "tool_call_ids": [
                item["call_id"]
                for r in ends
                for item in (r["data"].get("output_ref") or {}).get("output", [])
                if isinstance(item, dict)
                and item.get("type") == "function_call"
                and item.get("call_id")
            ]
            if ends and isinstance(ends[-1]["data"].get("output_ref"), dict)
            else [],
            "events": headers,
        },
    }
