"""One trajectory through owned model and benchmark interfaces (RoboCasa/RoboTwin)."""

from __future__ import annotations

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.execution.policies.benchmark import BenchmarkPolicyExecution
from robouse_rsi.integrations.benchmarks.loading import load_benchmark
from robouse_rsi.integrations.models.loading import definition
from robouse_rsi.integrations.transport.policy import PolicyClient
from robouse_rsi.runtime.runners.action_chunks import ActionChunkRunner


def run(config: dict, *, recorder=None, workflow=None) -> dict:
    """Run one policy episode and close the policy client and benchmark session on exit."""
    name = config["benchmark"]
    entry = definition(config["model"])
    if name not in entry.benchmarks:
        raise ValueError(f"Model {config['model']} is incompatible with {name}")
    if name == "robodojo":
        raise ValueError(
            "Use python -m robouse_rsi serve robodojo to initialize SimulationApp before creating the scene"
        )
    if name == "robotwin":
        from robouse_rsi.integrations.benchmarks.codecs.robotwin import RoboTwinCodec

        codec = RoboTwinCodec(action_type="qpos")
    else:
        codec = None
    budget = int(config.get("max_decisions", 200))
    if budget < 1:
        raise ValueError("max_decisions must be positive")
    client = PolicyClient(config["endpoint"])
    if recorder is not None:
        from robouse_rsi.evaluation.runners.recording import RecordedObject

        client = RecordedObject(
            client, lambda: recorder, "policy", {"reset", "predict_actions"}, "executor"
        )
    try:
        with load_benchmark(
            name, settings=config.get("settings"), codec=codec
        ) as session:
            if recorder is not None:
                session = RecordedObject(
                    session,
                    lambda: recorder,
                    "benchmark",
                    {"reset", "observe", "execute", "result", "native_observation"},
                    "environment",
                )
            execution = BenchmarkPolicyExecution(session, client, config)
            return ActionChunkRunner(execution, max_turns=budget).run(workflow)
    finally:
        client.close()


def run_from_options(args) -> int:
    """Resolve the output directory and finalize episode records even on interruption."""
    config = load_mapping(args.config)
    if args.benchmark and config["benchmark"] != args.benchmark:
        raise ValueError("Requested benchmark differs from episode config")
    # Accept the existing --output result.json spelling, but use its parent as the run root.
    from robouse_rsi.runtime.launch.run_paths import configured_output
    from robouse_rsi.runtime.recording import ExperimentRecorder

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
        episode.finish(
            reason, verdict=result, source="benchmark.result" if result else None
        )
        recording.finish(reason)
        recording.close()
    return 0
