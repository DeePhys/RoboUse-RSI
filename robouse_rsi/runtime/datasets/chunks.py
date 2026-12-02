from collections import defaultdict


def _prediction_horizon(output):
    if isinstance(output, list):
        return len(output)
    if isinstance(output, dict):
        if isinstance(output.get("actions"), list):
            return len(output["actions"])
        if output.get("shape"):
            return output["shape"][0]
    return None


def _completed_receipts(frames_by_operation, call_starts, call_ends):
    receipts = {}
    for operation_id, group in frames_by_operation.items():
        start = call_starts.get(operation_id)
        end = call_ends.get(operation_id)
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
        if not all(
            start["sequence"] < control_frame["sequence"] < end["sequence"]
            for control_frame in group
        ):
            continue
        receipts[operation_id] = (start, end, group)
    return receipts


def completed_chunks(rows, frames):
    """Select complete control batches for a stopped/failed episode.

    A policy prediction is one batch. A successful enclosing delegation may
    intentionally consume a shorter prefix (replanning, budget or grasp stop).
    If that delegation failed, only a fully executed prediction is accepted.
    Outside policies, an acknowledged benchmark execute is the native batch.
    Every accepted frame needs a matching successful execution receipt.
    """
    call_starts = {}
    call_ends = {}
    by_sequence = {}
    for row in rows:
        by_sequence[row["sequence"]] = row
        operation_id = row.get("operation_id")
        if operation_id and row["event"] == "call.started":
            call_starts[operation_id] = row
        elif operation_id and row["event"] in {"call.completed", "call.failed"}:
            call_ends[operation_id] = row

    def chain(operation_id):
        seen = set()
        while operation_id and operation_id not in seen:
            seen.add(operation_id)
            yield operation_id
            operation_id = call_starts.get(operation_id, {}).get("parent_operation_id")

    policy_scope_ids = {
        operation_id
        for operation_id, row in call_starts.items()
        if row["category"] == "runtime"
        and row["data"].get("operation") in {"policy.run", "policy.delegate"}
    }
    predictions = defaultdict(list)
    for operation_id, row in call_starts.items():
        if row["category"] != "policy" or row["data"].get("operation") != "predict_actions":
            continue
        # Independent policy hosts may not have a delegation wrapper.
        scope = next(
            (p for p in chain(row.get("parent_operation_id")) if p in policy_scope_ids),
            row.get("parent_operation_id"),
        )
        predictions[scope].append((operation_id, row, call_ends.get(operation_id)))

    frames_by_operation = defaultdict(list)
    for frame in frames:
        row = by_sequence.get(frame["sequence"], {})
        frames_by_operation[row.get("operation_id")].append(frame)
    receipts = _completed_receipts(frames_by_operation, call_starts, call_ends)
    candidates = []

    def add(group, finish, evidence, source):
        group = sorted(group, key=lambda control_frame: control_frame["sequence"])
        if not group or any(
            next_frame["control_step"] != previous_frame["control_step"] + 1
            for previous_frame, next_frame in zip(group, group[1:])
        ):
            return
        candidates.append(
            {
                "source": source,
                "operation_id": evidence,
                "end_sequence": finish,
                "control_start": group[0]["control_step"],
                "control_end_exclusive": group[-1]["control_step"] + 1,
                "source_event_sequences": [control_frame["sequence"] for control_frame in group],
            }
        )

    # New runtimes record the actual execution horizon (which can be shorter
    # than the model prediction horizon). Use these boundaries when available.
    chunk_starts = {}
    finished_chunk_ids = set()
    covered_sequences = set()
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
            finished_chunk_ids.add(data.get("chunk_id"))
            group = [
                control_frame
                for _, (receipt_start, receipt_end, receipt_frames) in receipts.items()
                if start["sequence"]
                < receipt_start["sequence"]
                < receipt_end["sequence"]
                < row["sequence"]
                and (
                    row.get("operation_id") in set(chain(receipt_start.get("parent_operation_id")))
                )
                for control_frame in receipt_frames
            ]
            covered_sequences.update(control_frame["sequence"] for control_frame in group)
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
        if chunk_id in finished_chunk_ids:
            continue
        operation = start.get("operation_id")
        boundary = call_ends.get(operation, {}).get("sequence", float("inf"))
        boundary = min(
            [boundary]
            + [
                other_start["sequence"]
                for other_start in chunk_starts.values()
                if other_start.get("operation_id") == operation
                and other_start["sequence"] > start["sequence"]
            ]
        )
        for receipt_start, receipt_end, group in receipts.values():
            if start["sequence"] < receipt_start["sequence"] < receipt_end[
                "sequence"
            ] < boundary and operation in set(chain(receipt_start.get("parent_operation_id"))):
                covered_sequences.update(control_frame["sequence"] for control_frame in group)

    policy_controls = set()
    for scope, predicted in predictions.items():
        predicted.sort(key=lambda p: p[1]["sequence"])
        scope_end = call_ends.get(scope)
        scope_output = (scope_end or {}).get("data", {}).get("output_ref")
        scope_ok = bool(
            scope_end
            and scope_end["event"] == "call.completed"
            and isinstance(scope_output, dict)
            and scope_output.get("status") == "completed"
        )
        scope_controls = [
            control_frame
            for _, (receipt_start, _, receipt_frames) in receipts.items()
            if scope in set(chain(receipt_start.get("parent_operation_id")))
            for control_frame in receipt_frames
        ]
        scope_ok = scope_ok and scope_output.get("executed_steps") == len(scope_controls)
        for index, (operation_id, start, end) in enumerate(predicted):
            if index + 1 < len(predicted):
                stop = predicted[index + 1][1]["sequence"]
            elif scope_end:
                stop = scope_end["sequence"]
            else:
                stop = float("inf")
            batch = []
            for control_id, (control_start, control_end, group) in receipts.items():
                parents = set(chain(control_start.get("parent_operation_id")))
                same_scope = scope in parents if scope is not None else not parents
                if same_scope and start["sequence"] < control_start["sequence"] < stop:
                    policy_controls.add(control_id)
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
                or any(control_frame["sequence"] in covered_sequences for control_frame in batch)
            ):
                continue
            horizon = _prediction_horizon(end["data"].get("output_ref"))
            # Completed scopes establish intentionally bounded consumption.
            # Failed/open scopes require the complete prediction, never a guess.
            if (horizon and len(batch) == horizon) or (
                scope_ok and horizon and len(batch) <= horizon
            ):
                finish = max(
                    call_ends[by_sequence[control_frame["sequence"]]["operation_id"]]["sequence"]
                    for control_frame in batch
                )
                add(batch, finish, operation_id, "policy_prediction")

    for operation_id, (start, end, group) in receipts.items():
        parents = set(chain(start.get("parent_operation_id")))
        if (
            operation_id in policy_controls
            or parents & policy_scope_ids
            or any(control_frame["sequence"] in covered_sequences for control_frame in group)
        ):
            continue  # A one-step transport call is not a policy chunk.
        request = start["data"].get("input_ref")
        requested = end["data"].get("output_ref", {}).get("requested")
        if isinstance(request, dict) and isinstance(request.get("actions"), list):
            requested = len(request["actions"])
        if requested == len(group):
            add(group, end["sequence"], operation_id, "benchmark_execute")

    accepted = {sequence for chunk in candidates for sequence in chunk["source_event_sequences"]}
    selected = [control_frame for control_frame in frames if control_frame["sequence"] in accepted]
    return selected, {
        "rule": "completed_execution_chunks_v1",
        "minimum_unit": "one_executed_chunk",
        "candidate_frames": len(frames),
        "retained_frames": len(selected),
        "chunks": sorted(candidates, key=lambda c: c["end_sequence"]),
        "excluded": [
            {
                "source_event_sequence": control_frame["sequence"],
                "control_step": control_frame["control_step"],
                "reason": "incomplete_or_unverified_chunk",
            }
            for control_frame in frames
            if control_frame["sequence"] not in accepted
        ],
    }
