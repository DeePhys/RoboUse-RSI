"""Preserve native setup, support-arm initialization, reporting and video saving."""

import hashlib
import json
import types
from pathlib import Path

from robouse_rsi.runtime.artifacts import ArtifactStore


def _run_reported_episode(
    environment, config_path, output, *, task, runner, method, capture_only=False
):
    """Retain native setup, support-arm interaction, reporting and video saving."""
    if capture_only:
        return runner(environment, config_path, output, task=task, capture_only=True)
    output = Path(output)
    result = None
    original = environment.eval_one_episode
    prepared = getattr(environment, "evaluation_prepared", False)

    def episode(instance):
        nonlocal result
        # run_eval registered the task reward and score predicates exactly once.
        instance.evaluation_prepared = True
        result = runner(instance, config_path, output, task=task)
        if not instance.is_episode_end():
            # A done/command-budget/clean-agent-exit stops the attempt through
            # RoboDojo's final-check path. This flag means active/valid until
            # termination, not success; only the reward manager decides success.
            instance.success[0] = False
            instance.is_episode_end()

    try:
        environment.eval_one_episode = types.MethodType(episode, environment)
        environment.run_eval()
        report = Path(environment.save_dir) / "_result.json"
        native = json.loads(report.read_text())
        details = native.get("details", {})
        if len(details) != 1:
            raise ValueError(f"Expected exactly one native {method} episode report")
        row = next(iter(details.values()))
        if bool(row["success"]) != result["success"]:
            raise ValueError("Native report disagrees with the final reward predicate")
        if int(row["layout_id"]) != int(environment.env_seeds[0]):
            raise ValueError("Native report refers to a different layout")
        result["native_report"] = str(report)
        result["native_report_sha256"] = hashlib.sha256(report.read_bytes()).hexdigest()
        result["native_score"] = float(row["score"]) * 100
        ArtifactStore(output).write("result.json", result)
        return result
    except BaseException as exc:
        if result is not None:
            result.update(completed=False, scored=False, success=None, status="native_report_error")
            result["error"] = {"type": type(exc).__name__, "detail": str(exc)}
            ArtifactStore(output).write("result.json", result)
        raise
    finally:
        environment.eval_one_episode = original
        environment.evaluation_prepared = prepared


def run_reported_episode(
    environment, config_path, output, *, task, runner, method, capture_only=False
):
    import os

    from robouse_rsi.config.documents import load_mapping
    from robouse_rsi.runtime.recording import ExperimentRecorder, collect_native_video

    config = load_mapping(config_path)
    config["experiment"] = {
        "benchmark": "robodojo",
        "task": task,
        "method": method.lower(),
        "seed": int(getattr(environment, "eval_seed", 0)),
    }
    experiment = ExperimentRecorder(output, config)
    episode = experiment.episode()
    previous = os.environ.get("ROBOUSE_RSI_NATIVE_RECORDING_ROOT")
    os.environ["ROBOUSE_RSI_NATIVE_RECORDING_ROOT"] = str(experiment.root)
    result = None
    reason = "infrastructure_error"
    try:
        with episode.scope():
            episode.event(
                "runtime",
                "method.configured",
                data={"method": method, "capture_only": capture_only},
            )
            result = _run_reported_episode(
                environment,
                config_path,
                episode.workspace / "execution",
                task=task,
                runner=runner,
                method=method,
                capture_only=capture_only,
            )
            episode.event("runtime", "method.finished", data=result)
            if not capture_only:
                collect_native_video(episode, environment.save_dir)
        reason = "capture_only" if capture_only else "completed"
        if (
            not capture_only
            and result.get("completed") is True
            and result.get("scored") is True
            and result.get("status") == "call_budget"
        ):
            # A clean policy turn limit is a scored native termination. Preserve
            # its reason in the canonical record instead of losing it as completed.
            reason = "call_budget"
        return result
    except BaseException as exc:
        reason = "interrupted" if isinstance(exc, KeyboardInterrupt) else "infrastructure_error"
        episode.event(
            "runtime", "method.failed", data={"type": type(exc).__name__, "detail": str(exc)}
        )
        raise
    finally:
        verdict = (
            result.get("benchmark")
            if result and result.get("scored") and reason in {"completed", "call_budget"}
            else None
        )
        episode.finish(reason, verdict=verdict, source="benchmark.result" if verdict else None)
        experiment.finish(reason)
        experiment.close()
        if previous is None:
            os.environ.pop("ROBOUSE_RSI_NATIVE_RECORDING_ROOT", None)
        else:
            os.environ["ROBOUSE_RSI_NATIVE_RECORDING_ROOT"] = previous
