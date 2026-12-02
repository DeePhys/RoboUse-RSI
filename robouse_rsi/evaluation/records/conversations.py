"""Pair observable LLM inputs and outputs; session telemetry is not a dialogue."""

from robouse_rsi.evaluation.metrics.token_usage import normalize_usage as _usage


def conversations(rows, presenter, execution=None, *, operation_names=None, role_names=None):
    OPERATIONS, ROLES = operation_names or {}, role_names or {}
    groups, sessions, errors = {}, {}, []

    def read(value):
        try:
            return presenter.value(value)
        except (OSError, ValueError, KeyError) as exc:
            errors.append(str(exc))
            return {"unavailable": "Attachment temporarily unavailable", "reference": value}

    # Group service calls by their exact operation ID, scoped to an episode.
    for row in rows:
        d = row["data"]
        if row.get("category", "llm") != "llm":
            continue
        if row["event"] not in {
            "call.started",
            "call.completed",
            "call.failed",
            "request.submitted",
            "response.received",
            "usage.reported",
            "shell.session.started",
            "shell.session.progress",
            "shell.session.completed",
        }:
            continue
        if d.get("operation") in {"finish", "reset", "health"}:
            continue
        key = (row["episode_id"], row.get("operation_id") or row["event_id"])
        group = groups.setdefault(
            key,
            {
                "rows": [],
                "first": row,
                "started": None,
                "ended": None,
                "input": None,
                "adapter_input": None,
                "output": None,
                "messages": [],
                "feedback": [],
                "usage": None,
                "model": None,
                "session": None,
                "native": False,
            },
        )
        group["rows"].append(row)
        if row["event"] == "shell.session.started":
            group["started"] = row
            group["input"] = {"prompt": read(d.get("prompt"))}
            group["model"] = d.get("model")
            group["session"] = d.get("session_id")
            group["native"] = True
        elif row["event"] in {"shell.session.progress", "shell.session.completed"}:
            if group["output"] is None:
                group["output"] = {"public_events": []}
            group["output"]["public_events"].extend(read(d.get("events", [])))
            group["session"] = d.get("session_id")
            group["native"] = True
            if row["event"] == "shell.session.completed":
                group["ended"] = row
                group["output"]["returncode"] = d.get("returncode")
                group["usage"] = _usage(d.get("accounting", {}).get("reported_usage"))
        elif row["event"] == "call.started":
            group["started"] = row
            group["input"] = read(d.get("input_ref"))
            group["adapter_input"] = group["input"]
            group["model"] = d.get("model") or d.get("settings", {}).get("model")
            group["session"] = d.get("session_id")
            group["native"] = d.get("operation") == "next"
        elif row["event"] in {"call.completed", "call.failed"}:
            group["ended"] = row
            group["output"] = read(d.get("output_ref"))
        elif row["event"] == "request.submitted":
            group["input"] = read(d.get("body", d.get("request", d)))
        elif row["event"] == "response.received":
            group["output"] = read(d.get("body", d))
        if d.get("usage") is not None:
            group["usage"] = _usage(read(d["usage"]))
    for group in groups.values():
        if group["session"] and group["native"]:
            key = (group["first"]["episode_id"], group["session"])
            sessions.setdefault(key, {"groups": [], "usage": None, "status": None, "events": []})[
                "groups"
            ].append(group)

    for group in groups.values():
        if group["first"]["event"].startswith("shell.session.") and group["session"]:
            session = sessions[(group["first"]["episode_id"], group["session"])]
            session["usage"] = group["usage"]
            session["events"] = group["rows"]
            session["status"] = (
                "completed"
                if group["ended"] and group["ended"]["data"].get("returncode") == 0
                else "running"
                if not group["ended"]
                else "failed"
            )

    # Native SDK operation IDs can point to the session's first next() call.
    # Never use that ID to assign cumulative usage to one decision.
    for row in rows:
        if row["event"] != "sdk.event":
            continue
        d = row["data"]
        key = (row["episode_id"], d.get("session_id"))
        session = sessions.setdefault(
            key, {"groups": [], "usage": None, "status": None, "events": []}
        )
        session["events"].append(row)
        payload = d.get("payload", {})
        if d.get("method") == "thread/tokenUsage/updated":
            session["usage"] = _usage(payload.get("token_usage", {}).get("total"))
        elif d.get("method") == "turn/completed":
            session["status"] = payload.get("turn", {}).get("status")
        item = payload.get("item", {})
        if item.get("type") == "agentMessage":
            candidates = [
                g
                for g in session["groups"]
                if g["first"]["sequence"] <= row["sequence"]
                and (g["ended"] is None or row["sequence"] <= g["ended"]["sequence"])
            ]
            if len(candidates) == 1:
                candidates[0]["messages"].append(read(item.get("text")))
                candidates[0]["rows"].append(row)

    # Feedback carries the exact tool call ID even when delivered by next()/finish().
    tools = {}
    for group in groups.values():
        output = group["output"]
        if isinstance(output, dict) and output.get("kind") == "call":
            tools[(group["first"]["episode_id"], group["session"], output.get("id"))] = group
    for row in rows:
        d = row["data"]
        if row["event"] != "call.started" or d.get("operation") not in {"next", "finish"}:
            continue
        payload = read(d.get("input_ref"))
        for feedback in payload.get("feedback", []) if isinstance(payload, dict) else []:
            group = tools.get((row["episode_id"], d.get("session_id"), feedback.get("id")))
            if group is not None:
                group["feedback"].append(feedback)
                group["rows"].append(row)

    # Structured ICL/function-call outputs use call_id, independent of the RPC operation ID.
    function_tools = {}
    for group in groups.values():
        output = group["output"]
        calls = output.get("output", []) if isinstance(output, dict) else []
        for call in calls if isinstance(calls, list) else []:
            if (
                isinstance(call, dict)
                and call.get("type") == "function_call"
                and call.get("call_id")
            ):
                function_tools[(group["first"]["episode_id"], call["call_id"])] = group
        for source in group["rows"]:
            for identifier in source["data"].get("tool_call_ids", []):
                function_tools[(group["first"]["episode_id"], identifier)] = group
        if isinstance(output, dict):
            for choice in output.get("choices", []):
                for call in choice.get("message", {}).get("tool_calls", []):
                    if call.get("id"):
                        function_tools[(group["first"]["episode_id"], call["id"])] = group
    for row in rows:
        if row.get("category") == "runtime" and row["event"] == "tool_results":
            receipt = read(row["data"].get("record"))
            if isinstance(receipt, dict):
                group = function_tools.get((row["episode_id"], receipt.get("call_id")))
                if group is not None:
                    group["feedback"].append({"source": "execution_receipt", "result": receipt})
                    group["rows"].append(row)
    items = []
    for group in groups.values():
        first, end = group["first"], group["ended"]
        incoming, output = group["input"], group["output"]
        if incoming is None and output is None and not end:
            continue
        shell_session = first["event"].startswith("shell.session.")
        failed = end and (
            end["event"] == "call.failed" or (shell_session and end["data"].get("returncode") != 0)
        )
        status = (
            "Failed" if failed else "Returned" if end or output is not None else "Awaiting response"
        )
        if (
            not end
            and output is None
            and execution in {"completed", "error", "interrupted", "budget_exhausted"}
        ):
            status = "No response recorded"
        name = OPERATIONS.get(
            (group["started"] or first)["data"].get("operation"), "Model interaction"
        )
        if group["native"]:
            name = "Model decision"
        if isinstance(output, dict) and output.get("kind") == "call":
            name = OPERATIONS.get(output.get("name"), output.get("name", "Tool call"))
        if isinstance(output, dict) and output.get("kind") == "error":
            status = "Failed"
        native_note = (
            "This input contains initialization or new tool feedback. Earlier context stays in the same session; the full SDK context is not exposed."
            if group["native"]
            else None
        )
        if shell_session:
            if not end:
                status = "Running" if execution in {None, "running"} else "No end event recorded"
            name = "Shell model session (public records)"
            native_note = "Public records of the full shell session. Per-turn CLI inputs are not exposed; this is not a per-request training sample."
        unique = {r["event_id"]: r for r in group["rows"]}
        items.append(
            {
                "event_id": first["event_id"],
                "operation_id": first.get("operation_id"),
                "episode_id": first["episode_id"],
                "category": "llm",
                "sequence": first["sequence"],
                "timestamp": first["timestamp"],
                "role": first.get("role"),
                "interaction": {
                    "title": name,
                    "status": status,
                    "model": group["model"],
                    "role": ROLES.get(first.get("role"), first.get("role")),
                    "input": incoming,
                    "adapter_input": group["adapter_input"],
                    "output": output,
                    "messages": group["messages"],
                    "feedback": group["feedback"],
                    "input_images": presenter.images(incoming),
                    "output_images": presenter.images(output),
                    "feedback_images": presenter.images(group["feedback"]),
                    "usage": None if group["native"] else group["usage"],
                    "native": group["native"],
                    "note": native_note,
                    "duration_ms": end["data"].get("duration_ms") if end else None,
                    "error": end["data"].get("error_type") if failed else None,
                    "session": group["session"],
                    "sources": sorted(unique.values(), key=lambda r: r["sequence"]),
                },
            }
        )
    return {
        "items": items,
        "sessions": [
            {
                "episode_id": key[0],
                "session_id": key[1],
                "usage": value["usage"],
                "status": value["status"],
                "events": value["events"],
            }
            for key, value in sessions.items()
            if value["events"] or value["groups"]
        ],
        "errors": errors,
    }
