"""A successful terminal chunk can be frozen, but failed/cancelled runs cannot."""

import json
from dataclasses import asdict

import pytest

from robouse_rsi.cli.main import main
from robouse_rsi.core.decisions import Capability
from robouse_rsi.runtime.recording import ExperimentRecorder


@pytest.mark.parametrize("layout", ["legacy", "experiment"])
@pytest.mark.parametrize(
    "status,reason,episode_reason,success,accepted",
    [
        ("completed", "", "finished", True, True),
        ("completed", "", "finished", False, False),
        ("completed", "", "finished", None, False),
        ("completed", "", "cancelled", True, False),
        ("interrupted", "environment_terminal", "environment_terminal", True, True),
        ("interrupted", "environment_terminal", "finished", True, False),
        ("interrupted", "environment_terminal", "environment_terminal", False, False),
        ("cancelled", "environment_terminal", "environment_terminal", True, False),
        (
            "interrupted",
            "controller_or_environment_interruption",
            "environment_terminal",
            True,
            False,
        ),
    ],
)
def test_freeze_terminal_requires_actual_success(
    tmp_path, layout, status, reason, episode_reason, success, accepted
):
    schema = {"type": "object"}
    specs = [Capability(name, name, schema) for name in ("segment", "back_project", "pi0_pick")]
    capabilities = [asdict(s) for s in specs]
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
    verdict = {"success": success}
    if layout == "legacy":
        (tmp_path / "capabilities.json").write_text(json.dumps(capabilities))
        (tmp_path / "memory.json").write_text(json.dumps(units))
        if success is not None:
            (tmp_path / "result.json").write_text(
                json.dumps({"benchmark": verdict, "agent": {"status": episode_reason}})
            )
    else:
        run = ExperimentRecorder(tmp_path)
        episode = run.episode()
        episode.event("runtime", "capabilities.registered", data={"capabilities": capabilities})
        for unit in units:
            episode.event("runtime", "memory.appended", data={"unit": unit})
        episode.finish(episode_reason, verdict=verdict)
        run.close()
        if success is None:
            (episode.directory / "result.json").unlink()

    output = tmp_path / "plan.json"
    args = [
        "memory",
        "freeze",
        "--run",
        str(tmp_path),
        "--task",
        "general_pickup",
        "--output",
        str(output),
    ]
    if accepted:
        assert main(args) == 0
        plan = json.loads(output.read_text())
        assert plan["actions"][0]["action"] == "pi0_pick"
    else:
        with pytest.raises(ValueError, match="Cannot freeze"):
            main(args)
        assert not output.exists()
