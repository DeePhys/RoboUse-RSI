"""Single-image judge service requests and response envelopes."""

from dataclasses import dataclass, replace
from pathlib import Path
from typing import TypedDict


@dataclass(frozen=True)
class SessionInput:
    prompt: str
    image: Path | None = None
    session_id: str | None = None

    @classmethod
    def from_file(
        cls, path: str | Path, *, image: str | Path | None = None, session_id: str | None = None
    ) -> "SessionInput":
        return cls(
            Path(path).read_text(encoding="utf-8"),
            Path(image) if image is not None else None,
            session_id,
        )

    def next_turn(
        self, prompt: str, session_id: str, *, image: str | Path | None = None
    ) -> "SessionInput":
        """Keep only the explicit session handle; each turn supplies its own image."""
        return replace(
            self,
            prompt=prompt,
            session_id=session_id,
            image=Path(image) if image is not None else None,
        )


class JudgeResponse(TypedDict, total=False):
    result: str
    session_id: str
    duration_ms: int
    usage: dict[str, int]
