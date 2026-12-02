import glob
import json
import os


def _duration_seconds(directory, pattern, key, scale):
    total = 0.0
    for path in glob.glob(os.path.join(directory, pattern)):
        # Audit metadata repeats the response timing; count each call once.
        if path.endswith(".call.json"):
            continue
        try:
            with open(path) as stream:
                value = (json.load(stream) or {}).get(key)
            if value:
                total += float(value) / scale
        except Exception:
            pass
    return round(total, 1)


def _async_metrics(directory, events_json, treatment_seconds, stale_steps, stale_interventions):
    timing_path = os.path.join(directory, "async_timing.jsonl")
    if not os.path.exists(timing_path):
        return {}

    advance_seconds = wait_seconds = intervention_seconds = hold_seconds = 0.0
    advance_windows = rule_stops = 0
    with open(timing_path) as stream:
        for line in stream:
            try:
                timing = json.loads(line)
            except Exception:
                continue
            duration = float(timing.get("t1", 0)) - float(timing.get("t0", 0))
            if duration < 0 or duration > 1e5:
                continue
            kind = timing.get("kind")
            if kind == "adv":
                advance_seconds += duration
                advance_windows += 1
            elif kind == "wait":
                wait_seconds += duration
            elif kind == "iv":
                intervention_seconds += duration
            elif kind == "hold":
                hold_seconds += duration
            elif kind == "rule_stop":
                rule_stops += 1

    events = json.loads(events_json)
    # Policy time hidden behind screening/judging adds to an equivalent synchronous run.
    hidden_seconds = advance_seconds - wait_seconds
    return {
        "async": 1,
        "adv_s": round(advance_seconds, 1),
        "adv_windows": advance_windows,
        "wait_s": round(wait_seconds, 1),
        "iv_s": round(intervention_seconds, 1),
        "hidden_s": round(hidden_seconds, 1),
        "sync_equiv_s": round(int(treatment_seconds) + advance_seconds - wait_seconds, 1),
        "async_skipped": sum(1 for event in events if event.get("judge") == "async_skipped"),
        "async_ran_while_judging": sum(
            1 for event in events if event.get("judge") == "async_ran_while_judging"
        ),
        "async_batched": sum(1 for event in events if event.get("judge") == "async_batched"),
        "hold_s": round(hold_seconds, 1),
        "rule_stops": rule_stops,
        "stale_steps": int(stale_steps) if stale_steps is not None else None,
        "stale_ivs": int(stale_interventions) if stale_interventions is not None else None,
    }


def result_record(arguments):
    (
        cell,
        task,
        seed,
        episode,
        control_success,
        treatment_success,
        judge_calls,
        interventions,
        events,
        window_chunks,
        lane,
        family,
        lookahead,
        compactions,
        screened_windows,
        control_seconds,
        treatment_seconds,
        directory,
    ) = arguments[:18]
    model_seconds = (
        _duration_seconds(directory, "judge_w*.json", "duration_ms", 1000.0)
        + _duration_seconds(directory, "act_w*.json", "duration_ms", 1000.0)
        + _duration_seconds(directory, "act*/*/exec_*.json", "duration_ms", 1000.0)
    )
    screen_seconds = _duration_seconds(directory, "screen_w*.json", "dt", 1.0)
    async_metrics = _async_metrics(
        directory,
        events,
        treatment_seconds,
        arguments[18] if len(arguments) > 18 else None,
        arguments[19] if len(arguments) > 19 else None,
    )
    return {
        **async_metrics,
        "cell": cell,
        "task": task,
        "seed": int(seed),
        "episode": int(episode),
        "supervision_backend": "paired_supervision",
        "control_success": None if control_success == "None" else control_success == "True",
        "treatment_success": treatment_success == "True",
        "judge_calls": int(judge_calls),
        "interventions": int(interventions),
        "events": json.loads(events),
        "window_chunks": int(window_chunks),
        "lane": int(lane),
        "policy_family": family,
        "lookahead": int(lookahead),
        "compactions": int(compactions),
        "screened_windows": int(screened_windows),
        "ctrl_s": int(control_seconds),
        "treat_s": int(treatment_seconds),
        "model_s": model_seconds,
        "screen_s": screen_seconds,
    }
