"""Shared provider and execution settings for native code policies."""

import math
import os
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from urllib.parse import urlsplit

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.utils.paths import PROJECT_ROOT


@dataclass(frozen=True)
class CodePolicyConfig:
    method: dict = field(default_factory=lambda: {"name": "native_policy"})
    policy_python: Path = PROJECT_ROOT / ".venvs/pyrualean/bin/python"
    sam3_checkpoint: Path | None = None
    model: str = "gpt-6-astra"
    instructions: str = ""
    model_transport: str = "http"
    base_url: str | None = None
    api_key_env: str = "OPENAI_API_KEY"
    reasoning_effort: str = "high"
    max_turns: int = 100
    max_wall_seconds: float = 5400
    wrap_up_seconds: float = 30
    max_tokens: int = 8192
    nudges: int = 20
    request_timeout_seconds: float = 900

    def __post_init__(self):
        if not isinstance(self.instructions, str):
            raise ValueError("instructions must be a string")
        if self.model_transport not in ("http", "codex"):
            raise ValueError("model_transport must be http or codex")
        if self.model_transport == "codex" and self.reasoning_effort not in (
            "low",
            "medium",
            "high",
            "xhigh",
        ):
            raise ValueError("Codex requires low, medium, high or xhigh effort")
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("model must be nonempty")
        if not isinstance(self.api_key_env, str) or not re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_]*", self.api_key_env
        ):
            raise ValueError("api_key_env must name an environment variable, not contain a key")
        if self.reasoning_effort not in ("none", "minimal", "low", "medium", "high", "xhigh"):
            raise ValueError("Invalid reasoning_effort")
        for name in ("max_turns", "max_tokens", "nudges"):
            value = getattr(self, name)
            if type(value) is not int or value < (0 if name == "nudges" else 1):
                raise ValueError(f"Invalid {name}")
        for name in ("max_wall_seconds", "wrap_up_seconds", "request_timeout_seconds"):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive")
        if self.base_url is not None:
            self.validate_url(self.base_url)

    @staticmethod
    def validate_url(value):
        if not isinstance(value, str):
            raise ValueError("base_url must be an HTTP(S) URL")
        parsed = urlsplit(value)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("base_url must be HTTP(S), without credentials, query or fragment")
        return value.rstrip("/")

    def endpoint(self):
        return self.validate_url(
            self.base_url
            or os.environ.get("PYRUALEAN_BASE_URL")
            or os.environ.get("OPENAI_BASE_URL")
            or "https://api.openai.com/v1"
        )

    def checkpoint(self):
        value = self.sam3_checkpoint or os.environ.get("SAM3_CHECKPOINT_PATH")
        if not value:
            raise ValueError("Set sam3_checkpoint or SAM3_CHECKPOINT_PATH")
        path = Path(value).expanduser().absolute()
        if not path.is_file():
            raise FileNotFoundError(path)
        return path

    @classmethod
    def load(cls, path):
        path = Path(path).expanduser().absolute()
        data = load_mapping(path)
        if "components" in data or "extends" in data or data.get("schema_version") in (2, 3):
            from robouse_rsi.config.method import prepare_method

            data = prepare_method(path).config
        from robouse_rsi.config.prompt_sources import instructions_from_file, resolve_prompt_paths

        data = instructions_from_file(
            resolve_prompt_paths(data, base=path.parent), base=path.parent
        )
        unknown = set(data) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"Unknown code-policy settings: {sorted(unknown)}")
        for name in ("policy_python", "sam3_checkpoint"):
            if name not in data or (name == "sam3_checkpoint" and data[name] is None):
                continue
            if not isinstance(data[name], str) or not data[name].strip():
                raise ValueError(f"{name} must be a nonempty path")
            value = Path(data[name]).expanduser()
            data[name] = Path(
                os.path.abspath(value if value.is_absolute() else path.parent / value)
            )
        return cls(**data)

    def to_dict(self):
        return {k: str(v) if isinstance(v, Path) else v for k, v in asdict(self).items()}
