# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Assemble RoboProbe EEF planning with the existing joint execution runtime."""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from openrsi.components.agent.roboprobe.eef import EefAgentPolicy
from openrsi.components.agent.roboprobe.eef_docs import eef_docs_from_joint_docs
from openrsi.core.roboprobe import InfrastructureFailure
from openrsi.integrations.benchmarks.roboprobe.planner import _planner
from openrsi.integrations.providers.roboprobe_codex import planner_client_from_env
from openrsi.runtime.roboprobe import joint as joint_deploy


def _policy_factory(*, action_spec, env, task_env):
    return EefAgentPolicy(
        action_spec=replace(
            action_spec, docs=eef_docs_from_joint_docs(action_spec.docs)
        ),
        env=env,
        planner=_planner(task_env),
        client=planner_client_from_env(env),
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


