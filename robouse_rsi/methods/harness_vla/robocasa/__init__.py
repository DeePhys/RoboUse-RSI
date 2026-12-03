# Copyright 2026 The RPent Authors. Licensed under Apache-2.0 (see LICENSE).
# Adapted from RLinf/RPent robots/robocasa's environment, motion and geometry
# functions. RoboUse-RSI owns the session, tool dispatch, recording, and scoring.
"""RoboCasa tools and controller for HarnessVLA."""

from dataclasses import dataclass


@dataclass
class ToolResult:
    data: dict
