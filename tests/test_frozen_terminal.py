"""A successful terminal chunk can be frozen, but failed/cancelled runs cannot."""

import json
from dataclasses import asdict

import pytest

from robouse_rsi.core.decisions import Capability
from robouse_rsi.learning.distillation.frozen_plan import freeze_plan


@pytest.mark.parametrize(
    "status,reason,success,accepted",
    [
        ("interrupted", "environment_terminal", True, True),
        ("interrupted", "environment_terminal", False, False),
        ("cancelled", "environment_terminal", True, False),
        ("interrupted", "controller_or_environment_interruption", True, False),
    ],
)
def test_freeze_terminal_requires_actual_success(tmp_path, status, reason, success, accepted):
    schema = {"type": "object"}
    specs = [Capability(name, name, schema) for name in ("segment", "back_project", "pi0_pick")]
    (tmp_path / "capabilities.json").write_text(json.dumps([asdict(s) for s in specs]))
    records = [
        (
            "segment",
            {"text_prompt": "scissors"},
            {
                "found": True,
                "centroid_rc": [20, 30],
                "anchor_method": "sam3_mask_centroid_floor_v1",
                "mask_shape": [40, 60],
                "mask_moments": [1, 20, 30],
            },
            "completed",
            0,
        ),
        ("back_project", {"row": 20, "col": 30}, {"world_xyz": [0.2, 0.1, 0.8]}, "completed", 0),
        ("pi0_pick", {}, {"stop_reason": reason}, status, 68),
    ]
    units = []
    for name, args, data, state, steps in records:
        units.append(
            {
                "events": [
                    {"kind": "proposal", "content": {"data": {"name": name, "arguments": args}}},
                    {"kind": "feedback", "content": {"data": {"status": state, "data": data}}},
                ],
                "execution": {"executed_steps": steps},
            }
        )
    (tmp_path / "memory.json").write_text(json.dumps(units))
    (tmp_path / "result.json").write_text(
        json.dumps({"benchmark": {"success": success}, "agent": {"status": "environment_terminal"}})
    )
    if accepted:
        plan = freeze_plan(tmp_path, "general_pickup", tmp_path / "plan.json")
        assert plan["actions"][0]["action"] == "pi0_pick"
    else:
        with pytest.raises(ValueError, match="Cannot freeze"):
            freeze_plan(tmp_path, "general_pickup", tmp_path / "plan.json")
