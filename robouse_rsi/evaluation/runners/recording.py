"""Normalize native evaluation drivers while retaining their training products."""

import inspect
import os
import shutil
from dataclasses import asdict, replace

from robouse_rsi.runtime.recording import ExperimentRecorder


class RecordedObject:
    """Observe explicit public operations; delegate all other native attributes."""

    def __init__(self, target, recorder, category, operations, role):
        object.__setattr__(self, "_record_target", target)
        object.__setattr__(self, "_record_recorder", recorder)
        object.__setattr__(self, "_record_category", category)
        object.__setattr__(self, "_record_operations", operations)
        object.__setattr__(self, "_record_role", role)

    def __setattr__(self, name, value):
        setattr(self._record_target, name, value)

    def __getattr__(self, name):
        value = getattr(self._record_target, name)
        if name not in self._record_operations or not callable(value):
            return value

        def call(*args, **kwargs):
            recorder = self._record_recorder()
            if recorder is None:
                return value(*args, **kwargs)
            return recorder.call(
                self._record_category,
                name,
                lambda: value(*args, **kwargs),
                {"args": args, "kwargs": kwargs},
                role=self._record_role,
            )

        return call


def run_recorded_evaluation(function, cfg, *, client, **kwargs):
    """CLI boundary for specialized RoboCasa/rethink evaluations.

    Method-specific HDF5/branch datasets remain products, not transient cache.
    The native driver's result dictionary is returned unchanged to its caller.
    """
    recording = ExperimentRecorder(
        cfg.output_dir,
        asdict(cfg),
        mode=os.environ.get("ROBOUSE_RSI_RECORDING_MODE", "standard"),
    )
    product_root = recording.root / "products" / "native"
    product_root.mkdir(parents=True, exist_ok=True)
    local_cfg = replace(cfg, output_dir=product_root)
    factory = kwargs.pop(
        "env_factory", inspect.signature(function).parameters["env_factory"].default
    )
    active_episode = None
    episodes = []

    def create(*args, **settings):
        nonlocal active_episode
        episode = recording.episode(f"episode_{len(episodes):03d}", metadata=settings)
        episodes.append(episode)
        active_episode = episode
        env = factory(*args, **settings)
        return RecordedObject(
            env,
            lambda: episode,
            "benchmark",
            {"reset", "step", "get_observation", "_get_observations", "get_ep_meta"},
            "environment",
        )

    policy = RecordedObject(
        client,
        lambda: active_episode,
        "policy",
        {"infer", "predict_actions", "reset"},
        "executor",
    )
    reason = "error"
    try:
        result = function(local_cfg, client=policy, env_factory=create, **kwargs)
        for episode, verdict in zip(episodes, result.get("episodes", [])):
            episode.event(
                "benchmark", "result.received", data={"native_result": verdict}
            )
            episode.finish(
                "completed",
                verdict=verdict,
                source="native_evaluator",
                metrics={
                    "control_steps": verdict.get("episode_length", verdict.get("steps"))
                },
            )
        reason = "completed" if result.get("complete", False) else "incomplete"
        return result
    except BaseException as exc:
        reason = "interrupted" if isinstance(exc, KeyboardInterrupt) else "error"
        if active_episode is not None:
            active_episode.event(
                "runtime", "execution.failed", data={"error_type": type(exc).__name__}
            )
            active_episode.finish(reason)
        raise
    finally:
        for path in list(product_root.rglob("*.mp4")):
            target = recording.root / "media" / path.relative_to(product_root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), target)
        # Keep useful branch/sample datasets. Native transport logs are debugging only.
        for name in ("eval.log", "queries.jsonl", "result.json"):
            path = product_root / name
            if path.exists():
                if recording.mode == "debug":
                    target = recording.root / "debug" / name
                    target.parent.mkdir(exist_ok=True)
                    shutil.move(str(path), target)
                else:
                    path.unlink()
        recording.finish(reason)
        recording.close()
