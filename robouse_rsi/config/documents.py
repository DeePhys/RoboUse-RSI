"""Read JSON or safe YAML configuration documents; never execute configuration text."""

import json
from pathlib import Path


def load_mapping(path):
    source = Path(path).expanduser().resolve()
    text = source.read_text(encoding="utf-8")
    if source.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as exc:
            raise ValueError(
                "YAML configuration requires PyYAML; install robouse_rsi with its dependencies"
            ) from exc
        try:
            value = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise ValueError(f"Invalid YAML configuration: {source}") from exc
    else:
        value = json.loads(text)
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError(f"Configuration must be a mapping: {source}")
    return value
