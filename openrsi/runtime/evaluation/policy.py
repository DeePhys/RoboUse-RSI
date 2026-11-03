"""One trajectory through owned model and benchmark interfaces (RoboCasa/RoboTwin)."""

from __future__ import annotations

import json
from dataclasses import asdict

from openrsi.config.documents import load_mapping
from openrsi.core.types import Action, ActionChunk
from openrsi.integrations.benchmarks.loading import load_benchmark
from openrsi.integrations.models.loading import definition
from openrsi.integrations.transport.policy import PolicyClient


def run(config):
    name = config["benchmark"]
    entry = definition(config["model"])
    if name not in entry.benchmarks:
        raise ValueError(f"Model {config['model']} is incompatible with {name}")
    if name == "robodojo":
        raise ValueError(
            "Use openrsi serve robodojo to initialize SimulationApp before creating the scene"
        )
    if name == "robotwin":
        from openrsi.integrations.benchmarks.codecs.robotwin import RoboTwinCodec

        codec = RoboTwinCodec(action_type="qpos")
    else:
        codec = None
    client = PolicyClient(config["endpoint"])
    try:
        with load_benchmark(name, settings=config.get("settings"), codec=codec) as session:
            observation = session.reset(**config.get("reset", {}))
            client.reset()
            decisions = 0
            budget = int(config.get("max_decisions", 200))
            if budget < 1:
                raise ValueError("max_decisions must be positive")
            while not session.is_done() and decisions < budget:
                raw = session.native_observation()
                instruction = config.get("instruction") or observation.instruction
                if name == "robocasa":
                    from openrsi.integrations.benchmarks.observations.robocasa import (
                        prepare_observation,
                    )

                    payload = {
                        "instruction": instruction,
                        "seed": int(config.get("seed", 0)) + decisions,
                        "observation": prepare_observation(raw, config.get("flip_images", False)),
                    }
                else:
                    from openrsi.integrations.models.robotwin_observation import (
                        build_policy_request,
                    )

                    payload = build_policy_request(raw, instruction, reset=decisions == 0)
                actions = client.predict_actions(payload)
                if len(actions) == 0:
                    raise ValueError("Policy returned an empty chunk")
                chunk = ActionChunk(
                    tuple(Action("robot", "control", {"value": action}) for action in actions)
                )
                session.execute(chunk)
                decisions += 1
                observation = session.observe()
            result = asdict(session.result())
            if not session.is_done():
                result["status"] = "decision_budget_exhausted"
            result["decisions"] = decisions
            return result
    finally:
        client.close()


def run_from_options(args):
    config = load_mapping(args.config)
    if args.benchmark and config["benchmark"] != args.benchmark:
        raise ValueError("Requested benchmark differs from episode config")
    result = run(config)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    return 0
