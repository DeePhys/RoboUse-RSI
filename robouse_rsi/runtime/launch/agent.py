"""Launch an assembled agent and finalize the episode recording."""

import json
from dataclasses import asdict
from pathlib import Path

from robouse_rsi.config.agent import validate_config
from robouse_rsi.config.documents import load_mapping
from robouse_rsi.orchestration.assembly.agent import assemble, validate_workflow_capabilities
from robouse_rsi.orchestration.registry import builtin_workflows
from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry
from robouse_rsi.utils.io.json import atomic_json


def run_from_options(args):
    config = load_mapping(args.config)
    if "components" in config or "extends" in config or config.get("schema_version") in (2, 3):
        from robouse_rsi.config.method import prepare_method

        prepared = prepare_method(args.config)
        if prepared.kind != "agent":
            raise ValueError(
                "Use python -m robouse_rsi methods run for a recipe with learning stages"
            )
        config = prepared.config
    definitions, bindings = validate_config(config)
    from robouse_rsi.runtime.launch.run_paths import configured_output

    output = configured_output(config, args)
    workflow = builtin_workflows().build(config.get("method"), context_kind="agent")
    validate_workflow_capabilities(config, workflow)
    registry = builtin_registry()
    if args.dry_run and any(
        service_spec.adapter == "attached_benchmark" for service_spec in definitions.values()
    ):
        from robouse_rsi.runtime.hosts.robodojo_agent import preview_adapter

        registry.register("attached_benchmark", preview_adapter)
    with ServiceRuntime(definitions, bindings, registry) as services:
        if args.dry_run:
            print(
                json.dumps(
                    {
                        "bindings": services.describe(),
                        "agent": config["agent"],
                        "method": config.get("method", {"name": "agent"}),
                        "execution": "not_started",
                        "output": str(output),
                    },
                    indent=2,
                )
            )
            return 0
        print(f"Experiment output: {output}", flush=True)
        execute_agent(config, services, output, workflow=workflow)

    return 0


def execute_agent(config, services, output, *, workflow=None, reset=None, cancel=None):
    """Shared entry for standalone and simulator-hosted agent runs."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    recording = ExperimentRecorder(
        output, config, mode=config.get("recording", {}).get("mode", "standard")
    )
    episode = recording.episode()
    services.recorder = episode
    reason = "error"
    verdict = None
    result = None
    runner = None
    try:
        environment, runner = assemble(config, services, episode.directory, workflow=workflow)
        if cancel is not None:
            runner.cancel = cancel
        environment.reset(**(reset or {}))
        result = runner.run(
            trigger={
                "action_contract": environment.action_schema(),
                "experience": {
                    "root": "memory/",
                    "output": "output/",
                    "mode": config.get("experience", {}).get("mode", "evaluate"),
                },
            }
        )
        env_role = config.get("environment_role", "environment")
        if "result" in services.bindings[env_role].operations:
            verdict = environment.result()
        save_environment_artifacts(environment, services, config, episode)
        reason = result.status
        return {
            "agent": asdict(result),
            "benchmark": asdict(verdict) if verdict is not None else None,
        }
    except BaseException as exc:
        reason = "interrupted" if isinstance(exc, KeyboardInterrupt) else "error"
        episode.event("runtime", "execution.failed", data={"error_type": type(exc).__name__})
        raise
    finally:
        try:
            if runner is not None:
                save_agent_artifacts(runner, episode.directory)
        finally:
            episode.finish(
                reason,
                verdict=verdict,
                source="benchmark.result" if verdict is not None else None,
                metrics={"decisions": result.decisions, "tool_calls": result.tool_calls}
                if result
                else {},
            )
            recording.finish(reason)
            # Finish native sessions before removing their temporary working files.
            try:
                services.close()
            finally:
                recording.close()


def save_environment_artifacts(environment, services, config, episode):
    env_role = config.get("environment_role", "environment")
    if "execution_trace" not in services.bindings[env_role].operations:
        # Canonical benchmark previews are finalized by ExperimentRecorder for all methods.
        return
    trajectory = environment.execution_trace()
    from robouse_rsi.evaluation.records.episode_video import write_episode_video

    media = episode.experiment.root / "media" / episode.episode_id
    media.mkdir(parents=True, exist_ok=True)
    write_episode_video(trajectory, media / "trajectory.mp4")
    transitions = trajectory.get("transitions", [])
    atomic_json(
        media / "frames.json",
        {
            "fps": 20,
            "timebase": "recorded_control_steps_not_wall_clock",
            "frames": [{"frame": 0, "control_step": 0}]
            + [
                {"frame": frame_index + 1, "control_step": transition.get("step", frame_index + 1)}
                for frame_index, transition in enumerate(transitions)
            ],
        },
    )
    episode.event(
        "runtime",
        "media.created",
        data={
            "video": str((media / "trajectory.mp4").relative_to(episode.experiment.root)),
            "frames": str((media / "frames.json").relative_to(episode.experiment.root)),
        },
    )


def save_agent_artifacts(runner, directory):
    """Save a final state only; per-decision and tool evidence is already incremental."""
    recorder = getattr(runner, "recorder", None)
    if recorder is None:
        return
    recorder.event(
        "runtime", "capabilities.registered", data={"capabilities": runner.tools.specifications()}
    )
    recorder.event(
        "runtime", "memory.finalized", data={"unit_ids": [u.id for u in runner.memory.units()]}
    )
    if getattr(runner, "experience", None) is not None:
        recorder.event(
            "runtime",
            "experience.snapshot",
            data={
                "before": runner.experience_snapshot,
                "after": runner.experience.corpus.snapshot(),
                "reads": runner.experience.reads,
            },
        )
        if runner.experience.mode == "evaluate":
            runner.experience.corpus.verify(runner.experience_snapshot)
