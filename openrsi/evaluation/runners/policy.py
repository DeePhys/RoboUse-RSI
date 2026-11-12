"""One trajectory through owned model and benchmark interfaces (RoboCasa/RoboTwin)."""

from __future__ import annotations

from dataclasses import asdict

from openrsi.config.documents import load_mapping
from openrsi.core.types import Action, ActionChunk
from openrsi.integrations.benchmarks.loading import load_benchmark
from openrsi.integrations.models.loading import definition
from openrsi.integrations.transport.policy import PolicyClient


def run(config, *, recorder=None):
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
    if recorder is not None:
        from openrsi.evaluation.runners.recording import RecordedObject

        client = RecordedObject(
            client, lambda: recorder, "policy", {"reset", "predict_actions"}, "executor"
        )
    try:
        with load_benchmark(name, settings=config.get("settings"), codec=codec) as session:
            if recorder is not None:
                session = RecordedObject(
                    session,
                    lambda: recorder,
                    "benchmark",
                    {"reset", "observe", "execute", "result", "native_observation"},
                    "environment",
                )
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
    from openrsi.runtime.recording import ExperimentRecorder

    # Accept the existing --output result.json spelling, but use its parent as the run root.
    from openrsi.runtime.run_paths import configured_output

    config.setdefault("experiment", {}).setdefault("method", "policy")
    output = configured_output(config, args)
    root = output.parent if output.suffix == ".json" else output
    print(f"Experiment output: {root}", flush=True)
    recording = ExperimentRecorder(
        root, config, mode=config.get("recording", {}).get("mode", "standard")
    )
    episode = recording.episode()
    reason, result = "error", None
    try:
        result = run(config, recorder=episode)
        reason = result["status"]
    except KeyboardInterrupt:
        reason = "interrupted"
        raise
    finally:
        episode.finish(reason, verdict=result, source="benchmark.result" if result else None)
        recording.finish(reason)
        recording.close()
    return 0
