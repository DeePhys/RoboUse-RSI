"""Recover complete executed batches from causal calls, never predicted actions alone."""

from collections import defaultdict


def completed_chunks(rows, frames):
    """Select complete control batches for a stopped/failed episode.

    A policy prediction is one batch. A successful enclosing delegation may
    intentionally consume a shorter prefix (replanning, budget or grasp stop).
    If that delegation failed, only a fully executed prediction is accepted.
    Outside policies, an acknowledged benchmark execute is the native batch.
    Every accepted frame needs a matching successful execution receipt.
    """
    starts, ends, by_sequence = {}, {}, {}
    for row in rows:
        by_sequence[row["sequence"]] = row
        op = row.get("operation_id")
        if op and row["event"] == "call.started":
            starts[op] = row
        elif op and row["event"] in {"call.completed", "call.failed"}:
            ends[op] = row

    def chain(op):
        seen = set()
        while op and op not in seen:
            seen.add(op)
            yield op
            op = starts.get(op, {}).get("parent_operation_id")

    policy_scopes = {
        op
        for op, row in starts.items()
        if row["category"] == "runtime"
        and row["data"].get("operation") in {"policy.run", "policy.delegate"}
    }
    predictions = defaultdict(list)
    for op, row in starts.items():
        if row["category"] != "policy" or row["data"].get("operation") != "predict_actions":
            continue
        # Independent policy hosts may not have a delegation wrapper.
        scope = next(
            (p for p in chain(row.get("parent_operation_id")) if p in policy_scopes),
            row.get("parent_operation_id"),
        )
        predictions[scope].append((op, row, ends.get(op)))

    controls = defaultdict(list)
    for frame in frames:
        row = by_sequence.get(frame["sequence"], {})
        controls[row.get("operation_id")].append(frame)
    receipts, candidates = {}, []
    for op, group in controls.items():
        start, end = starts.get(op), ends.get(op)
        if not start or not end or end["event"] != "call.completed":
            continue
        if start["category"] != "benchmark" or start["data"].get("operation") != "execute":
            continue
        output = end["data"].get("output_ref")
        if not isinstance(output, dict):
            continue
        count = output.get("executed")
        if type(count) is not int or count <= 0 or count != len(group):
            continue
        if output.get("status", "completed") != "completed":
            continue
        if not all(start["sequence"] < f["sequence"] < end["sequence"] for f in group):
            continue
        receipts[op] = (start, end, group)

    def add(group, finish, evidence, source):
        group = sorted(group, key=lambda f: f["sequence"])
        if not group or any(
            b["control_step"] != a["control_step"] + 1 for a, b in zip(group, group[1:])
        ):
            return
        candidates.append(
            {
                "source": source,
                "operation_id": evidence,
                "end_sequence": finish,
                "control_start": group[0]["control_step"],
                "control_end_exclusive": group[-1]["control_step"] + 1,
                "source_event_sequences": [f["sequence"] for f in group],
            }
        )

    # New runtimes record the actual execution horizon (which can be shorter
    # than the model prediction horizon). Use these boundaries when available.
    chunk_starts, closed, covered = {}, set(), set()
    for row in rows:
        if row["category"] != "runtime":
            continue
        data = row["data"]
        if row["event"] == "action_chunk.started":
            chunk_starts[data.get("chunk_id")] = row
        elif row["event"] == "action_chunk.finished":
            start = chunk_starts.get(data.get("chunk_id"))
            if not start or start.get("operation_id") != row.get("operation_id"):
                continue
            closed.add(data.get("chunk_id"))
            group = [
                f
                for _, (a, b, fs) in receipts.items()
                if start["sequence"] < a["sequence"] < b["sequence"] < row["sequence"]
                and (row.get("operation_id") in set(chain(a.get("parent_operation_id"))))
                for f in fs
            ]
            covered.update(f["sequence"] for f in group)
            requested = start["data"].get("requested_steps")
            if (
                data.get("status") == "completed"
                and len(group) == data.get("executed_steps")
                and requested == data.get("requested_steps")
                and (
                    len(group) == requested
                    or (
                        data.get("stop_reason") == "grasp_heuristic" and 0 < len(group) <= requested
                    )
                )
            ):
                add(group, row["sequence"], data["chunk_id"], "action_chunk")

    for chunk_id, start in chunk_starts.items():
        if chunk_id in closed:
            continue
        operation = start.get("operation_id")
        boundary = ends.get(operation, {}).get("sequence", float("inf"))
        boundary = min(
            [boundary]
            + [
                r["sequence"]
                for r in chunk_starts.values()
                if r.get("operation_id") == operation and r["sequence"] > start["sequence"]
            ]
        )
        for a, b, group in receipts.values():
            if start["sequence"] < a["sequence"] < b["sequence"] < boundary and operation in set(
                chain(a.get("parent_operation_id"))
            ):
                covered.update(f["sequence"] for f in group)

    policy_controls = set()
    for scope, predicted in predictions.items():
        predicted.sort(key=lambda p: p[1]["sequence"])
        scope_end = ends.get(scope)
        scope_output = (scope_end or {}).get("data", {}).get("output_ref")
        scope_ok = bool(
            scope_end
            and scope_end["event"] == "call.completed"
            and isinstance(scope_output, dict)
            and scope_output.get("status") == "completed"
        )
        scope_controls = [
            f
            for _, (a, _, fs) in receipts.items()
            if scope in set(chain(a.get("parent_operation_id")))
            for f in fs
        ]
        scope_ok = scope_ok and scope_output.get("executed_steps") == len(scope_controls)
        for index, (op, start, end) in enumerate(predicted):
            stop = (
                predicted[index + 1][1]["sequence"]
                if index + 1 < len(predicted)
                else (scope_end["sequence"] if scope_end else float("inf"))
            )
            batch = []
            for control_op, (control_start, control_end, group) in receipts.items():
                parents = set(chain(control_start.get("parent_operation_id")))
                same_scope = scope in parents if scope is not None else not parents
                if same_scope and start["sequence"] < control_start["sequence"] < stop:
                    policy_controls.add(control_op)
                    if (
                        end
                        and end["event"] == "call.completed"
                        and (
                            end["sequence"]
                            < control_start["sequence"]
                            < control_end["sequence"]
                            < stop
                        )
                    ):
                        batch.extend(group)
            if (
                not end
                or end["event"] != "call.completed"
                or not batch
                or any(f["sequence"] in covered for f in batch)
            ):
                continue
            output = end["data"].get("output_ref")
            if isinstance(output, list):
                horizon = len(output)
            elif isinstance(output, dict) and isinstance(output.get("actions"), list):
                horizon = len(output["actions"])
            elif isinstance(output, dict) and output.get("shape"):
                horizon = output["shape"][0]
            else:
                horizon = None
            # Completed scopes establish intentionally bounded consumption.
            # Failed/open scopes require the complete prediction, never a guess.
            if (horizon and len(batch) == horizon) or (
                scope_ok and horizon and len(batch) <= horizon
            ):
                finish = max(
                    ends[by_sequence[f["sequence"]]["operation_id"]]["sequence"] for f in batch
                )
                add(batch, finish, op, "policy_prediction")

    for op, (start, end, group) in receipts.items():
        parents = set(chain(start.get("parent_operation_id")))
        if (
            op in policy_controls
            or parents & policy_scopes
            or any(f["sequence"] in covered for f in group)
        ):
            continue  # A one-step transport call is not a policy chunk.
        request = start["data"].get("input_ref")
        requested = end["data"].get("output_ref", {}).get("requested")
        if isinstance(request, dict) and isinstance(request.get("actions"), list):
            requested = len(request["actions"])
        if requested == len(group):
            add(group, end["sequence"], op, "benchmark_execute")

    accepted = {s for chunk in candidates for s in chunk["source_event_sequences"]}
    selected = [f for f in frames if f["sequence"] in accepted]
    return selected, {
        "rule": "completed_execution_chunks_v1",
        "minimum_unit": "one_executed_chunk",
        "candidate_frames": len(frames),
        "retained_frames": len(selected),
        "chunks": sorted(candidates, key=lambda c: c["end_sequence"]),
        "excluded": [
            {
                "source_event_sequence": f["sequence"],
                "control_step": f["control_step"],
                "reason": "incomplete_or_unverified_chunk",
            }
            for f in frames
            if f["sequence"] not in accepted
        ],
    }
