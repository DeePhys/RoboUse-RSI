"""OpenRSI policy-tool slot backed by the configured policy continuation.

The legacy ``call_cosmos`` RPC can execute Cosmos, pi0.5 or RoboTwin policies;
this module adds no world-model generation or imagined observations.
"""
from ..robot.policy import Policy

PolicyTools = Policy

__all__ = ["PolicyTools"]
