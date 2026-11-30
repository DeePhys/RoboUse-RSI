"""Snapshot lifecycle shared by different learned-knowledge content formats."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol


class KnowledgeProvider(Protocol):
    def bind(
        self, config: dict, executor: str, access: str, trial: Path, snapshot: Mapping | None
    ) -> None: ...
    def freeze(self) -> Mapping[str, Any]: ...
    def verify(self, snapshot: Mapping[str, Any]) -> None: ...
