"""Latest HexaShell general-tools preset, with only explicit task resources."""

import math
from dataclasses import dataclass, field
from pathlib import Path

from robouse_rsi.config.code_policy import CodePolicyConfig

REVISION = "e0190ddb757955131578e9f9071f4ee8e7113f7a"


def source_record():
    return {
        "project": "HexaShell",
        "edition": "standard",
        "runtime": "shared_adaptation",
        "revision": REVISION,
        "implementation": "robouse_rsi",
        "toolset": "general_robot",
        "bundled_task_priors": False,
    }


@dataclass(frozen=True)
class RobotCellsConfig(CodePolicyConfig):
    cell_method: dict = field(default_factory=lambda: {"name": "robot_cells"})
    api: str = "openai"
    images_max: int = 20
    images_low: int = 14
    images_bytes_max: int = 10_000_000
    jpeg_quality: int = 90
    cell_cpu_seconds: float = 120
    cell_idle_seconds: float = 150
    cell_total_seconds: float = 1800
    skill_file: str | None = None
    score_file: str | None = None
    sam3_url: str | None = None
    history_reasoning: bool = False
    stream: bool = True
    motion: str = "v1"
    system_prompt_files: tuple[str, ...] | None = None
    robot_api: tuple[str, ...] | None = None

    def __post_init__(self):
        super().__post_init__()
        from robouse_rsi.execution.tools.robot_api import select_api

        select_api(self.robot_api)
        if self.system_prompt_files is not None:
            from robouse_rsi.config.prompt_sources import read_prompt

            if (
                not isinstance(self.system_prompt_files, (list, tuple))
                or not self.system_prompt_files
            ):
                raise ValueError("system_prompt_files must be a nonempty list of prompt paths")
            for source in self.system_prompt_files:
                read_prompt(source)
        if self.api not in ("openai", "anthropic"):
            raise ValueError("api must be openai or anthropic")
        if self.model_transport == "codex" and self.api != "openai":
            raise ValueError("Codex transport cannot use Anthropic")
        for name in ("images_max", "images_low", "images_bytes_max", "jpeg_quality"):
            if type(getattr(self, name)) is not int or getattr(self, name) < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.images_low > self.images_max or self.jpeg_quality > 100:
            raise ValueError("Invalid image window or JPEG quality")
        for name in ("cell_cpu_seconds", "cell_idle_seconds", "cell_total_seconds"):
            x = getattr(self, name)
            if type(x) not in (int, float) or not math.isfinite(x) or x <= 0:
                raise ValueError(f"Invalid {name}")
        for name in ("history_reasoning", "stream"):
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be boolean")
        if self.motion not in ("v1", "v2", "v3"):
            raise ValueError("motion must be v1, v2 or v3")
        if self.api == "anthropic" and not self.stream:
            raise ValueError("Anthropic requires streaming")
        if self.sam3_url:
            self.validate_url(self.sam3_url)
        for name in ("skill_file", "score_file"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not Path(value).is_absolute()):
                raise ValueError(f"{name} must be an explicit absolute path")

    @property
    def worker_command(self):
        return "robot-cells-worker"
