"""Shared service-to-policy bindings for agent and Python-cell execution."""

from dataclasses import replace

from robouse_rsi.execution.actions.capabilities import PolicyBinding
from robouse_rsi.integrations.models.observation import policy_observation
from robouse_rsi.robotics.representations.chunks import native_chunk


def bind_policy(services, definition, name, *, session=None):
    client = services.role(definition["role"], session=session)
    observation_format = definition.get("observation_format", "canonical")

    horizon = definition.get("replan_steps")
    if horizon is not None and (type(horizon) is not int or horizon < 1):
        raise ValueError("replan_steps must be a positive integer")

    def predict(observation, instruction):
        chunk = native_chunk(
            client.call(
                policy_observation(observation, instruction, observation_format),
                operation="predict_actions",
            ),
            name,
        )

        return replace(chunk, actions=chunk.actions[:horizon]) if horizon else chunk

    return PolicyBinding(predict, lambda: client.call(operation="reset"))
