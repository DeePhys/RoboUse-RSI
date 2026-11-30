"""Construct agent policies from validated declarative settings."""

from robouse_rsi.config.agent import policy_values
from robouse_rsi.orchestration.agents.policies import DecisionPolicy


def decision_policy(settings):
    return DecisionPolicy(**policy_values(settings))


def agent_policy(definition):
    settings = policy_values(definition["policy"])
    if "factory" in definition:
        settings.setdefault("instructions", "")
    return DecisionPolicy(**settings)
