"""Small, explicit configuration for the upstream RoboICL baseline."""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def absolute_path(value: str, base: Path) -> Path:
    # Do not resolve interpreter symlinks: doing so loses a venv's packages.
    return Path(os.path.abspath(base / Path(value).expanduser()))


@dataclass(frozen=True)
class RunConfig:
    task: str
    model: str
    data_root: Path
    sim_python: Path
    policy_python: Path
    source_root: Path = ROOT / "third_party/RoboICL"
    shots: int = 1
    seed: int = 0
    layout: int = 0
    variant: str = "standard"
    gpu: int = 0
    reasoning_effort: str = "xhigh"
    endpoint: str | None = None
    conda_exe: Path | None = None

    def __post_init__(self):
        if not isinstance(self.task, str) or not re.fullmatch(r"[A-Za-z0-9_]+", self.task):
            raise ValueError("task must be a RoboICL task identifier")
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("model is required")
        for name in ("shots", "seed", "layout", "gpu"):
            if type(getattr(self, name)) is not int or getattr(self, name) < 0:
                raise ValueError(f"{name} must be a nonnegative integer")
        if self.shots not in (0, 1):
            raise ValueError("RoboICL baseline supports shots=0 or shots=1")
        if self.variant not in ("standard", "random"):
            raise ValueError("variant must be standard or random")
        if self.reasoning_effort not in ("low", "medium", "high", "xhigh", "max"):
            raise ValueError("unsupported reasoning_effort")
        if self.endpoint is not None and (
            not isinstance(self.endpoint, str) or not self.endpoint.strip()
        ):
            raise ValueError("endpoint must be a nonempty URL")

    @classmethod
    def load(cls, path: str | Path) -> RunConfig:
        path = Path(path).absolute()
        values = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(values, dict):
            raise ValueError("configuration must be a JSON object")
        unknown = values.keys() - {field.name for field in fields(cls)}
        if unknown:
            raise ValueError(f"unknown configuration keys: {', '.join(sorted(unknown))}")
        required = {"task", "model", "data_root", "sim_python", "policy_python"}
        if missing := required - values.keys():
            raise ValueError(f"missing configuration keys: {', '.join(sorted(missing))}")
        for name in (
            "source_root",
            "data_root",
            "sim_python",
            "policy_python",
            "conda_exe",
        ):
            if name not in values or (name == "conda_exe" and values[name] is None):
                continue
            if not isinstance(values[name], str) or not values[name].strip():
                raise ValueError(f"{name} must be a nonempty path")
            values[name] = absolute_path(values[name], path.parent)
        return cls(**values)

    def to_dict(self) -> dict:
        return {
            key: str(value) if isinstance(value, Path) else value
            for key, value in asdict(self).items()
        }
