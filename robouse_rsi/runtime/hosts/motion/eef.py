# Adapted from RoboProbe (Apache-2.0); see LICENSE.
"""Assemble RoboProbe EEF planning with the existing joint execution runtime."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from robouse_rsi.core.motion import InfrastructureFailure
from robouse_rsi.integrations.benchmarks.robodojo.motion.planner import _planner
from robouse_rsi.robotics.guidance.x5_cartesian import eef_docs_from_joint_docs
from robouse_rsi.runtime.hosts.motion import joint as joint_deploy
from robouse_rsi.utils.plugins import load_factory


def _policy_factory(*, action_spec, env, task_env, client):
    return load_factory(
        env.get(
            "ROBOUSE_RSI_MOTION_POLICY_FACTORY",
            "robouse_rsi.methods.robo_probe.policy.eef:EefAgentPolicy",
        )
    )(
        action_spec=replace(action_spec, docs=eef_docs_from_joint_docs(action_spec.docs)),
        env=env,
        planner=_planner(task_env),
        client=client,
    )


def eval_one_episode(TASK_ENV: Any, model_client: Any) -> None:
    joint_deploy.eval_one_episode(
        TASK_ENV,
        model_client,
        policy_factory=_policy_factory,
    )


def eval_one_episode_batch(TASK_ENV: Any, model_client: Any) -> None:
    num_envs = int(getattr(TASK_ENV, "num_envs", 1) or 1)
    if num_envs > 1:
        raise InfrastructureFailure(
            f"RoboDojo started {num_envs} environments; Inspect EEF supports one "
            "conversation per environment. Set eval_batch=false."
        )
    eval_one_episode(TASK_ENV, model_client)
