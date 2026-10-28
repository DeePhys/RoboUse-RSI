"""One judge turn's prompt, image and conversation continuation handle."""
from dataclasses import dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class AgentContext:
    prompt: str
    image: Path | None = None
    session_id: str | None = None

    @classmethod
    def from_file(cls, path: str | Path, *, image: str | Path | None = None,
                  session_id: str | None = None) -> "AgentContext":
        return cls(Path(path).read_text(encoding="utf-8"),
                   Path(image) if image is not None else None, session_id)

    def next_turn(self, prompt: str, session_id: str, *,
                  image: str | Path | None = None) -> "AgentContext":
        """Keep only the explicit session handle; each turn supplies its own image."""
        return replace(self, prompt=prompt, session_id=session_id,
                       image=Path(image) if image is not None else None)
