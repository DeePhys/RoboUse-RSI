# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Prepare verified TRAIN chunks for model rendering without executing labels."""

import hashlib
import json
from copy import deepcopy

from robouse_rsi.config.robots.robodojo_observation import STATE_KEYS
from robouse_rsi.context.protocols.tool_calls import omitted_interval
from robouse_rsi.evaluation.detection.action_tracking import tracking_receipt
from robouse_rsi.integrations.benchmarks.references.robodojo.reference_checks import (
    verify_training_manifest,
)
from robouse_rsi.integrations.benchmarks.references.robodojo.reference_observations import (
    result_observations,
)
from robouse_rsi.utils.serialization import plain


def prepare_tool_reference(
    demo,
    convert,
    consistency=None,
    *,
    cameras=("cam_head",),
    image_profile="thumbnail_jpeg",
    include_result_observations=False,
):
    """Load/validate once. The returned records contain no deferred I/O or converters."""
    if consistency is None and demo.get("geometry_profile"):
        verify_training_manifest(demo)
    examples = demo["examples"]
    if not examples or examples[0]["frame"] != 0:
        raise ValueError("Tool-call few-shot requires frame 0 and its following action chunk")
    prepared = deepcopy(demo)
    source_id = hashlib.sha256(demo["sha256"].encode()).hexdigest()[:16]
    prepared["source_id"] = source_id
    prepared["include_result_observations"] = include_result_observations
    prepared["endpoints"] = (
        result_observations(demo, cameras=cameras, image_profile=image_profile)
        if include_result_observations
        else {}
    )
    previous_result = 0
    for example in prepared["examples"]:
        start, end = example["frame"], example["result_frame"]
        tensor = example["action_tensor"]
        count = len(tensor)
        if (
            type(start) is not int
            or type(end) is not int
            or start < previous_result
            or count < 1
            or end != start + count
            or example["action_step_interval_inclusive"] != [start, end - 1]
        ):
            raise ValueError(
                "TRAIN chunks require ordered, non-overlapping observation/action/result intervals"
            )
        # Validate every row using the same converter and limits as live actions.
        commands = plain(convert(tensor, example["state"]))
        if len(commands) != count:
            raise ValueError("TRAIN conversion must not truncate an action chunk")
        state = {k: deepcopy(example["state"][k]) for k in STATE_KEYS if k in example["state"]}
        result_state = {
            k: deepcopy(example["result_state"][k])
            for k in STATE_KEYS
            if k in example["result_state"]
        }
        example["state"], example["result_state"] = state, result_state
        example["gap_before"] = (
            omitted_interval("TRAIN", previous_result, start, episode_id=source_id)
            if include_result_observations and start > previous_result
            else None
        )
        ledger = [{"step": start + i + 1, "command": command} for i, command in enumerate(commands)]
        receipt = {
            "source": "TRAIN",
            "executed_step_interval": [start, end],
            "predicted_steps": count,
            "dispatched_steps": count,
            "executed_steps": count,
            "unexecuted_steps": 0,
            "executed_prediction_indices_inclusive": [0, count - 1],
            "executed_command_ledger_sha256": hashlib.sha256(
                json.dumps(ledger, sort_keys=True).encode()
            ).hexdigest(),
            "last_submitted_command": commands[-1],
            "latest_tracking": tracking_receipt(commands[-1], result_state),
            "result_state": result_state,
            # The dataset supplies targets and next states, not controller events
            # or episode outcomes. Null preserves that distinction from live logs.
            "controller_events": None,
            "sampled_steps": [start, end],
            "terminal": None,
            "success": None,
        }
        example["receipt"] = receipt
        previous_result = end
    terminal = prepared.get("terminal_observation")
    if terminal is not None:
        if terminal["frame"] != demo["total_frames"] - 1 or terminal["frame"] < previous_result:
            raise ValueError(
                "Final TRAIN observation must be the true final source frame after selected chunks"
            )
    prepared["terminal_gap"] = (
        omitted_interval("TRAIN", previous_result, terminal["frame"], episode_id=source_id)
        if terminal is not None
        and include_result_observations
        and terminal["frame"] > previous_result
        else None
    )
    return prepared
