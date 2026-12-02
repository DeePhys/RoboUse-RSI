"""Replay archived observations/responses through the owned agent, without inference.

This checks context and actions against recorded evidence; it does not rerun physics.
Run: python -m robouse_rsi.cli.main replay RUN_DIRECTORY --output REPORT_DIRECTORY
"""

from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import numpy as np

from robouse_rsi.runtime.launch.policy import load_policy
from robouse_rsi.runtime.services import (
    AdapterRegistry,
    RoleBinding,
    ServiceRuntime,
    ServiceSpec,
)
from robouse_rsi.runtime.services.objects import ObjectAdapter
from robouse_rsi.utils.serialization import plain


def rows(path: Path) -> list[dict]:
    """Read nonempty JSON lines from an archive in their original order."""
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def _load_replay_inputs(run: Path, output: Path):
    """Read a unified recording or a legacy Astra archive in replay order."""
    if (run / "manifest.json").exists():
        import yaml

        from robouse_rsi.evaluation.records.experiments import events

        records = events(run, resolve=True)

        def saved(name):
            return [
                r["data"]["record"] for r in records if r["data"].get("source") == name
            ]

        exchanges = saved("exchanges.jsonl")
        observations = {x["step"]: x for x in saved("observations.jsonl")}
        receipts = saved("tool_results.jsonl")
        calibration_values = saved("head_calibration_context.jsonl")
        config = yaml.safe_load((run / "config.yaml").read_text())
        harness = output / "replay-harness.json"
        harness.write_text(json.dumps(config["harness"]))
    else:
        episode = next((run / "astra").glob("*/exchanges.jsonl")).parent
        exchanges = rows(episode / "exchanges.jsonl")
        observations = {x["step"]: x for x in rows(episode / "observations.jsonl")}
        receipts = rows(episode / "tool_results.jsonl")
        calibration = episode / "head_calibration_context.jsonl"
        calibration_values = rows(calibration) if calibration.exists() else []
        harness = run / "harness.json"
    return exchanges, observations, receipts, calibration_values, harness


def replay(run: str | Path, output: str | Path, strategy: str = "anchored") -> dict:
    """Replay recorded policy responses and verify requests, actions, and execution receipts.

    Args:
        run: Directory containing a unified recording or a legacy Astra archive.
        output: Directory for the replay report and request mismatch diagnostics.
        strategy: Memory selection strategy passed to the replayed agent.

    Returns:
        Counts of matched requests, actions, and receipts, plus memory statistics.
    """
    run, output = Path(run), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    exchanges, observations, receipts, calibration_values, harness = (
        _load_replay_inputs(run, output)
    )
    if not exchanges:
        raise ValueError("No recorded ICL exchanges to replay")
    position = 0
    matched_actions = 0

    def generate(payload):
        nonlocal position
        expected = exchanges[position]["request"]
        if payload != expected:
            differing = [
                k
                for k in set(payload) | set(expected)
                if payload.get(k) != expected.get(k)
            ]
            (output / f"payload-{position + 1}-actual.json").write_text(
                json.dumps(payload)
            )
            raise AssertionError(f"Turn {position + 1} request differs: {differing}")
        response = deepcopy(exchanges[position]["response"])
        position += 1
        return response

    registry = AdapterRegistry()
    registry.register("recorded", lambda spec: ObjectAdapter({"generate": generate}))
    with (
        patch.dict(
            os.environ,
            {
                "ASTRA_HARNESS_CONFIG": str(harness),
                "ASTRA_LOG_DIR": str(output),
                "ROBOUSE_RSI_RECORDING_ROOT": str(output),
                "ROBOUSE_RSI_EPISODE_ID": "episode_000",
            },
        ),
        ServiceRuntime(
            {"recording": ServiceSpec("recorded")},
            {"planner": RoleBinding("recording", ("generate",))},
            registry,
        ) as services,
    ):
        agent = load_policy(
            "icl",
            {
                "provider": "codex",
                "model": exchanges[0]["request"]["model"],
                "planner": services.role("planner"),
                "memory_strategy": strategy,
            },
        )
        # Logs contain encoded camera images already; re-encoding would introduce JPEG loss.
        agent.archive[0] = deepcopy(observations[0])
        agent.step = 0
        if calibration_values:
            agent.head_calibration_context = calibration_values[0]
        for turn, exchange in enumerate(exchanges):
            assert agent.step == exchange["step"]
            commands = agent.get_action()
            receipt = receipts[turn]
            executed = receipt["full_executed_commands_local_only"]
            # Log entries are actual dispatched targets, distinct from predicted tensors.
            for index, entry in enumerate(executed):
                action = entry["command"]
                for key in action:
                    np.testing.assert_allclose(
                        commands[index][key], action[key], atol=0, rtol=0
                    )
                matched_actions += 1
                step = entry["step"]
                agent.archive[step] = deepcopy(observations[step])
                from robouse_rsi.evaluation.detection.action_tracking import (
                    tracking_receipt,
                )

                agent.ledger.append(
                    {
                        "resulting_step": step,
                        "executed_action": deepcopy(action),
                        "state_after": deepcopy(observations[step]["state"]),
                        "tracking": tracking_receipt(
                            action, observations[step]["state"]
                        ),
                    }
                )
                agent.step = step
        agent.finalize()
        from robouse_rsi.evaluation.records.experiments import events

        actual_receipts = [
            r["data"]["record"]
            for r in events(output, resolve=True)
            if r["data"].get("source") == "tool_results.jsonl"
        ]
        assert actual_receipts == receipts, "Execution receipts differ"
        report = {
            "requests_matched": position,
            "actions_matched": matched_actions,
            "receipts_matched": len(actual_receipts),
            "memory": agent.live_memory.stats,
            "model_calls": 0,
            "physics_reexecuted": False,
            "source_run": str(run.resolve()),
        }
        agent.close()
    (output / "replay-report.json").write_text(
        json.dumps(plain(report), indent=2) + "\n"
    )
    return report


def run_from_options(args) -> None:
    """Write replay diagnostics to the selected directory and print the summary."""
    print(json.dumps(replay(args.run, args.output), indent=2))
