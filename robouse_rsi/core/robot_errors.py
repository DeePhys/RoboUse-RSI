# Adapted from HexaShell e0190ddb757955131578e9f9071f4ee8e7113f7a (Apache-2.0).
# RoboUse-RSI: separate algorithms, model/benchmark adapters, process execution and recording.
# See LICENSE and THIRD_PARTY_NOTICES.md#hexashell.
"""Errors shared by the host-side tools."""


class Refused(ValueError):
    """A request the tools turn down (bad or impossible arguments); the cell sees a ValueError."""
