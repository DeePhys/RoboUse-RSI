# Copyright 2026 The RPent Authors.
# SPDX-License-Identifier: Apache-2.0
# Adapted from RPent by RoboUse-RSI contributors.

"""RoboCasa tools and controller for HarnessVLA."""

from dataclasses import dataclass


@dataclass
class ToolResult:
    data: dict
