# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Fail-closed policy RPC handling and preservation, without model API access."""

import json
import os
import shutil
from pathlib import Path

from robouse_rsi.integrations.providers.errors import safe_error_code


class PolicyServiceError(RuntimeError):
    pass


def policy_call(env, client, func_name, **kwargs):
    try:
        return client.call(func_name=func_name, **kwargs)
    except Exception as exc:
        # Do not persist raw exception bodies: providers can echo sensitive input.
        env._policy_failure = {
            "method": func_name,
            "exception_type": type(exc).__name__,
            "classification": "policy_service_failure",
            "official_score": None,
            "error_code": safe_error_code(exc),
        }
        raise PolicyServiceError(f"Policy RPC {func_name} failed; evaluation must stop") from None


def preserve_failure(env):
    root = Path(env.save_dir)
    destination = root / "interrupted_videos"
    destination.mkdir(parents=True, exist_ok=True)
    report = dict(env._policy_failure)
    report["videos"] = []
    report["video_errors"] = []
    # Remove writers from the normal abort/delete path even if finalization fails.
    for env_id in list(env.video_writers):
        writers = env.video_writers.pop(env_id)
        for camera, writer in writers.items():
            source = Path(writer.out_path)
            target = destination / f"env{env_id}_{camera}_interrupted.mp4"
            try:
                writer.close(announce=False)
                if target.exists():
                    raise FileExistsError("Preservation must not overwrite prior evidence")
                shutil.move(str(source), str(target))
                report["videos"].append(str(target))
            except Exception as exc:
                report["video_errors"].append({"camera": camera, "type": type(exc).__name__})
    path = root / "_infrastructure_failure.json"
    with path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    return report


def finalize_policy_failure(env):
    """Score an eligible healthy current state; never dispatch another action."""
    failure = getattr(env, "_policy_failure", None)
    minimum = int(os.environ.get("ROBODOJO_SCORE_POLICY_ERROR_MIN_STEPS", "0"))
    if minimum <= 0 or not failure or failure.get("classification") != "policy_service_failure":
        return False
    if failure.get("method") not in ("get_action", "update_obs", "finalize"):
        return False
    if env.num_envs != 1 or getattr(env, "unstable_envs", None):
        return False
    steps = int(env.take_action_cnt[0])
    if steps < minimum or getattr(env, "_scored_policy_failure", None):
        return False
    # Inspect an existing monitor only; do not create one for non-PhysX tasks.
    import sys

    for name, module in list(sys.modules.items()):
        if name.endswith("physx_warning_monitor") and hasattr(module, "get_monitor"):
            monitor = module.get_monitor()
            if monitor.is_fatal() or monitor.get_broken_envs():
                return False
    try:
        rewards = env.reward_manager.get_reward(final_check=True)
        env.success[0] = bool(rewards[0] > 1 - 1e-3)
        env.end_flag[0] = True
        env.get_obs_batch(env_idx_list=[0], last_frame=True)
    except Exception as exc:
        failure["final_score_error_type"] = type(exc).__name__
        return False
    env._scored_policy_failure = dict(
        failure,
        executed_steps=steps,
        minimum_steps=minimum,
        termination_reason="policy_service_error",
    )
    env._scored_policy_failure.pop("official_score", None)
    return True


class PolicyConnection:
    """Bound policy operations with failure reporting for the current environment."""

    def __init__(self, env, client):
        self.env = env
        self.client = client

    def call(self, operation, **kwargs):
        return policy_call(self.env, self.client, operation, **kwargs)
