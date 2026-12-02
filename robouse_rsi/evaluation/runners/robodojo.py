"""Select owned rollouts while retaining RoboDojo's evaluator and task scoring."""

from pathlib import Path
from types import MethodType

from robouse_rsi.execution.policies.failure import (
    finalize_policy_failure,
    preserve_failure,
)
from robouse_rsi.utils.io.json import atomic_json


def bind_evaluation(environment, rollout, batch_rollout=None) -> None:
    """Bind rollout callbacks to one RoboDojo instance and retain native scoring.

    Args:
        environment: Live environment whose evaluation methods will be replaced.
        rollout: Single-episode callback receiving the environment and model client.
        batch_rollout: Optional callback for batches of episodes.
    """
    native_run = environment.run_eval

    def execute(instance, selected):
        try:
            return selected(instance, instance.model_client)
        except Exception:
            if not isinstance(getattr(instance, "_policy_failure", None), dict):
                raise
            try:
                finalized = finalize_policy_failure(instance)
                if not finalized:
                    preserve_failure(instance)
            except Exception as preservation_error:
                # Keep the original execution error and disclose preservation failure.
                print(
                    f"RoboUse-RSI failed to preserve policy evidence: {type(preservation_error).__name__}",
                    flush=True,
                )
                finalized = False
            if not finalized:
                raise

    def single(instance):
        return execute(instance, rollout)

    def batch(instance):
        if batch_rollout is None:
            raise ValueError("No batch rollout configured")
        return execute(instance, batch_rollout)

    def run(instance):
        instance._policy_failure = None
        instance._scored_policy_failure = None
        instance._rollout_termination = None
        previous_details = set(instance.eval_result["details"])
        result = native_run()
        failure = instance._scored_policy_failure
        if failure:
            # Upstream computed all scores. Only annotate the opt-in interrupted
            # result; never present it as an ordinary completed evaluation.
            for key in set(instance.eval_result["details"]) - previous_details:
                instance.eval_result["details"][key].update(
                    interrupted=True,
                    score_kind="interrupted_current_state",
                    executed_steps=failure["executed_steps"],
                    policy_error=dict(failure),
                )
            instance.eval_result["policy_error"] = dict(failure)
            root = Path(instance.save_dir)
            atomic_json(root / "_result.json", instance.eval_result)
            atomic_json(
                root / "_policy_error.json",
                {
                    **failure,
                    "scored": True,
                    "score": instance.eval_result["score"],
                    "score_kind": "interrupted_current_state",
                },
            )
            instance.persist_resume_manifest()
        elif instance._rollout_termination:
            # A configured rollout budget is a valid evaluation endpoint. The
            # native evaluator has computed success/score and saved its video;
            # retain why it stopped and the number of actions actually executed.
            for key in set(instance.eval_result["details"]) - previous_details:
                instance.eval_result["details"][key].update(
                    instance._rollout_termination
                )
            atomic_json(Path(instance.save_dir) / "_result.json", instance.eval_result)
            instance.persist_resume_manifest()
        return result

    environment.eval_one_episode = MethodType(single, environment)
    environment.eval_one_episode_batch = MethodType(batch, environment)
    environment.run_eval = MethodType(run, environment)
