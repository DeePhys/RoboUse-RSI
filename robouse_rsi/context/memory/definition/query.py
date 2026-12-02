"""Explicit scope and immutable envelopes for experience retrieval."""

from dataclasses import dataclass

from robouse_rsi.context.memory.definition.unit import TypedContent


@dataclass(frozen=True)
class MemoryScope:
    level: str = "global"
    key: str = ""

    def __post_init__(self):
        if not isinstance(self.key, str):
            raise TypeError("Scope key must be a string")
        if self.level not in ("episode", "task", "task_class", "global"):
            raise ValueError("Unknown memory scope")
        if (self.level == "global") != (self.key == ""):
            raise ValueError("Non-global scopes require a key; global has no key")


@dataclass(frozen=True)
class MemoryQuery:
    instruction: str = ""
    situation: str = ""
    kind: str | None = None
    limit: int = 5
    task_slots: int = 3
    primitive_slots: int = 0
    scopes: tuple[MemoryScope, ...] = (MemoryScope(),)

    def __post_init__(self):
        if any(
            type(n) is not int or n < 0 for n in (self.limit, self.task_slots, self.primitive_slots)
        ):
            raise ValueError("Retrieval budgets must be nonnegative integers")
        if self.kind not in (None, "pnp", "mech"):
            raise ValueError("Unknown task kind")
        if not all(isinstance(scope, MemoryScope) for scope in self.scopes):
            raise TypeError("Query scopes must be MemoryScope values")


@dataclass(frozen=True)
class MemoryEntry:
    id: str
    scope: MemoryScope
    content: TypedContent
    source: str


@dataclass(frozen=True)
class MemoryMatch:
    entry: MemoryEntry
    score: float
    reason: str


@dataclass(frozen=True)
class RetrievalResult:
    query: MemoryQuery
    matches: tuple[MemoryMatch, ...]
