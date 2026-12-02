"""Count provider usage once per call, or once per cumulative SDK session."""


def normalize_usage(value):
    if not isinstance(value, dict):
        return None
    aliases = {
        "input_tokens": ("input_tokens", "prompt_tokens"),
        "output_tokens": ("output_tokens", "completion_tokens"),
        "cached_input_tokens": ("cached_input_tokens",),
    }
    result = {}
    for target, keys in aliases.items():
        for key in keys:
            if type(value.get(key)) is int:
                result[target] = value[key]
                break
    cached = (value.get("prompt_tokens_details") or value.get("input_tokens_details") or {}).get(
        "cached_tokens"
    )
    if type(cached) is int:
        result["cached_input_tokens"] = cached
    return result or None


def usage_metrics(rows):
    """Transport/cache copies are diagnostic, not additional billed calls.

    SDK totals belong to sessions even if emitted under changing next() IDs.
    Missing usage stays unknown; never infer it from response text or tokens.
    """
    rows = sorted((r for r in rows if r["category"] == "llm"), key=lambda r: r["sequence"])
    starts = {
        (r["episode_id"], r["operation_id"]): r["data"]
        for r in rows
        if r["event"] == "call.started"
    }
    calls = {}
    sessions = {}
    native_sessions = {}
    for row in rows:
        data = row["data"]
        operation = (row["episode_id"], row.get("operation_id") or row["event_id"])
        start = starts.get(operation, {})
        session = (
            row["episode_id"],
            data.get("service_id", start.get("service_id")),
            data.get("session_id", start.get("session_id")) or operation[1],
        )
        if start.get("operation") == "next":
            native_sessions[operation] = session
        if row["event"] == "sdk.event" and data.get("method") == "thread/tokenUsage/updated":
            usage = normalize_usage(data.get("payload", {}).get("token_usage", {}).get("total"))
            if usage:
                sessions[session] = usage
        elif row["event"] in {"usage.reported", "response.received", "call.completed"}:
            usage = normalize_usage(data.get("usage"))
            if usage:
                calls.setdefault(operation, {}).update(usage)
    values = [u for op, u in calls.items() if native_sessions.get(op) not in sessions]
    values.extend(sessions.values())
    totals = {"usage_observations": len(values)}
    for name in ("input_tokens", "output_tokens", "cached_input_tokens"):
        counts = [u[name] for u in values if name in u]
        if counts:
            totals[name] = sum(counts)
    return totals
