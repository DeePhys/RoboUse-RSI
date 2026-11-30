"""Only complete, acknowledged action batches survive an interrupted run."""

from robouse_rsi.runtime.datasets.chunks import completed_chunks


def trace(*, lengths=(3,), executed=(3,), scope_status=None, failed_prediction=False):
    rows, frames = [], []

    def row(category, event, op, parent=None, **data):
        item = {
            "sequence": len(rows) + 1,
            "category": category,
            "event": event,
            "operation_id": op,
            "parent_operation_id": parent,
            "data": data,
        }
        rows.append(item)
        return item

    row("runtime", "call.started", "delegate", operation="policy.run", input_ref={})
    for i, (length, consumed) in enumerate(zip(lengths, executed)):
        op = f"predict-{i}"
        row("policy", "call.started", op, "delegate", operation="predict_actions")
        row("policy", "call.completed", op, "delegate", output_ref=[{}] * length)
        for j in range(consumed):
            control = f"{op}-execute-{j}"
            row(
                "benchmark",
                "call.started",
                control,
                "delegate",
                operation="execute",
                input_ref={"actions": [{}]},
            )
            r = row("benchmark", "robot.transition", control)
            frames.append({"sequence": r["sequence"], "control_step": len(frames)})
            row(
                "benchmark",
                "call.completed",
                control,
                "delegate",
                output_ref={"executed": 1, "requested": 1, "status": "completed"},
            )
    if failed_prediction:
        row("policy", "call.started", "failed-predict", "delegate", operation="predict_actions")
        row("policy", "call.failed", "failed-predict", "delegate")
    if scope_status is not None:
        row(
            "runtime",
            "call.completed" if scope_status == "completed" else "call.failed",
            "delegate",
            output_ref={"status": scope_status, "executed_steps": sum(executed)},
        )
    return rows, frames


def test_keep_first_chunk_when_second_chunk_is_cut_short():
    rows, frames = trace(lengths=(3, 3), executed=(3, 2), scope_status="failed")
    kept, report = completed_chunks(rows, frames)
    assert [f["control_step"] for f in kept] == [0, 1, 2]
    assert len(report["chunks"]) == 1
    assert len(report["excluded"]) == 2


def test_prediction_without_execution_and_partial_first_chunk_do_not_qualify():
    for steps in (0, 2):
        rows, frames = trace(executed=(steps,), scope_status="failed")
        assert completed_chunks(rows, frames)[0] == []


def test_complete_chunk_survives_open_scope_and_next_prediction_failure():
    rows, frames = trace(failed_prediction=True)
    assert len(completed_chunks(rows, frames)[0]) == 3


def test_completed_delegation_can_have_intentionally_short_execution_horizon():
    rows, frames = trace(lengths=(50,), executed=(10,), scope_status="completed")
    kept, report = completed_chunks(rows, frames)
    assert len(kept) == 10
    assert len(report["chunks"]) == 1


def test_missing_receipt_or_control_gap_cannot_complete_chunk():
    rows, frames = trace()
    rows = [
        r
        for r in rows
        if not (r["operation_id"].endswith("execute-1") and r["event"] == "call.completed")
    ]
    assert completed_chunks(rows, frames)[0] == []
    rows, frames = trace()
    frames[-1]["control_step"] = 7
    assert completed_chunks(rows, frames)[0] == []


def test_direct_action_batch_requires_all_requested_controls():
    rows, frames = trace(lengths=(3,), executed=(3,))
    # Reuse acknowledged native controls outside any policy scope.
    rows = [r for r in rows if r["category"] == "benchmark"]
    for r in rows:
        r["parent_operation_id"] = "python-cell"
    assert len(completed_chunks(rows, frames)[0]) == 3
    for r in rows:
        if r["event"] == "call.started":
            r["data"]["input_ref"]["actions"] = [{}, {}]
    assert completed_chunks(rows, frames)[0] == []


def test_explicit_execution_horizon_survives_failed_delegation():
    rows, frames = trace(lengths=(50,), executed=(10,), scope_status="failed")
    # Leave sequence room for the execution horizon markers.
    for row in rows:
        row["sequence"] *= 10
    for frame in frames:
        frame["sequence"] *= 10
    start = {
        "sequence": 35,
        "category": "runtime",
        "event": "action_chunk.started",
        "operation_id": "delegate",
        "data": {"chunk_id": "chunk", "requested_steps": 10},
    }
    end = {
        "sequence": rows[-1]["sequence"] - 1,
        "category": "runtime",
        "event": "action_chunk.finished",
        "operation_id": "delegate",
        "data": {
            "chunk_id": "chunk",
            "requested_steps": 10,
            "executed_steps": 10,
            "status": "completed",
        },
    }
    rows = sorted([*rows, start, end], key=lambda r: r["sequence"])
    kept, report = completed_chunks(rows, frames)
    assert len(kept) == 10 and len(report["chunks"]) == 1
    assert report["chunks"][0]["source"] == "action_chunk"
    end["data"]["status"] = "interrupted"
    assert completed_chunks(rows, frames)[0] == []


def test_unfinished_direct_chunk_is_not_rescued_as_individual_transport_steps():
    rows, frames = trace(lengths=(3,), executed=(2,))
    rows = [r for r in rows if r["category"] == "benchmark"]
    for r in rows:
        r["parent_operation_id"] = "direct-tool"
    rows.insert(
        0,
        {
            "sequence": 3,
            "category": "runtime",
            "event": "action_chunk.started",
            "operation_id": "direct-tool",
            "data": {"chunk_id": "partial", "requested_steps": 3},
        },
    )
    assert completed_chunks(rows, frames)[0] == []
