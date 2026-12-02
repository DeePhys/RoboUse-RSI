from typing import Protocol, TypedDict


class KnowledgeDraft(TypedDict):
    filename: str
    content: str


class DistillationResult(TypedDict):
    drafts: list[KnowledgeDraft]
    summary: str


class ExperienceLearner(Protocol):
    def extract(self, evidence, *, cell: str, images=(), **options) -> DistillationResult: ...
