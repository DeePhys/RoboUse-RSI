# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Assemble RoboProbe EEF planning with the existing joint execution runtime."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from openrsi.components.agent.motion_planning.eef import EefAgentPolicy
from openrsi.components.agent.motion_planning.eef_docs import eef_docs_from_joint_docs
from openrsi.core.motion import InfrastructureFailure
from openrsi.integrations.benchmarks.motion.planner import _planner
from openrsi.runtime.motion_planning import joint as joint_deploy


def _policy_factory(*, action_spec, env, task_env, client):
    return EefAgentPolicy(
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
