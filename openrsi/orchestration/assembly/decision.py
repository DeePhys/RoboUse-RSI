"""Construct agent policies from validated declarative settings."""

from openrsi.config.agent import policy_values
from openrsi.orchestration.agents.policies import DecisionPolicy


def decision_policy(settings):
    return DecisionPolicy(**policy_values(settings))
