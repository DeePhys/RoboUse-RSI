"""Settings for the frozen HexaShell shell-agent workflow."""

import math
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.joint_motion import JointMotionSettings
from robouse_rsi.config.method.sections import document_path


@dataclass(frozen=True)
class HexaShellConfig:
    method: dict = field(default_factory=lambda: {"name": "shell_commands"})
    motion: dict = field(default_factory=dict)
    source_root: Path | None = None
    use_reference_notes: bool = False
    model: str = "gpt-6-astra"
    reasoning_effort: str = "xhigh"
    max_wall_seconds: float = 7200
    codex_bin: Path | None = None
    agent_python_packages: Path | None = None

    def __post_init__(self):
        if not isinstance(self.motion, dict):
            raise ValueError("motion must be a mapping")
        motion = JointMotionSettings(**self.motion)
        if self.source_root is not None and motion != JointMotionSettings():
            raise ValueError("External tool packs require their fixed default motion settings")
        if type(self.use_reference_notes) is not bool:
            raise ValueError("use_reference_notes must be boolean")
        if self.use_reference_notes and self.source_root is None:
            raise ValueError("Reference notes require an explicitly selected source_root")
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("model must be nonempty")
        if self.reasoning_effort not in (
            "none",
            "minimal",
            "low",
            "medium",
            "high",
            "xhigh",
            "max",
        ):
            raise ValueError("Invalid reasoning_effort")
        if (
            type(self.max_wall_seconds) not in (int, float)
            or not math.isfinite(self.max_wall_seconds)
            or self.max_wall_seconds <= 0
        ):
            raise ValueError("max_wall_seconds must be finite and positive")

    @classmethod
    def load(cls, path):
        path = document_path(str(path), Path.cwd()).absolute()
        data = load_mapping(path)
        unknown = set(data) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"Unknown HexaShell settings: {sorted(unknown)}")
        for name in ("source_root", "codex_bin", "agent_python_packages"):
            if name not in data or data[name] is None:
                continue
            if not isinstance(data[name], str) or not data[name].strip():
                raise ValueError(f"{name} must be a nonempty path")
            value = Path(data[name]).expanduser()
            # Preserve interpreter/binary symlinks and resolve relative to the config file.
            data[name] = Path(
                os.path.abspath(value if value.is_absolute() else path.parent / value)
            )
        return cls(**data)

    def to_dict(self):
        return {k: str(v) if isinstance(v, Path) else v for k, v in asdict(self).items()}
