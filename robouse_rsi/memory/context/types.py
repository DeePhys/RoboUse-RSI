"""Contracts shared by ICL context strategies."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from robouse_rsi.core.types import Interaction, Observation


@dataclass(frozen=True)
class Demonstration:
    task: str
    interactions: tuple[Interaction, ...]
    source_id: str = ""
    source_digest: str = ""


@dataclass(frozen=True)
class ContextRequest:
    observation: Observation
    interactions: tuple[Interaction, ...] = ()
    demonstrations: tuple[Demonstration, ...] = ()
    action_schema: Mapping[str, Any] = field(default_factory=dict)
    trajectory: tuple[Mapping[str, Any], ...] = ()


@dataclass(frozen=True)
class ModelContext:
    strategy: str
    instruction: str
    observation: Observation
    demonstrations: tuple[Demonstration, ...] = ()
    interactions: tuple[Interaction, ...] = ()
    action_schema: Mapping[str, Any] = field(default_factory=dict)
    trajectory: tuple[Mapping[str, Any], ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)
