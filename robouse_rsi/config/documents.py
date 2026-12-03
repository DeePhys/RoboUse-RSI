import json
import os
from pathlib import Path

from robouse_rsi.config.prompt_sources import resolve_prompt_path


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


def resolve_config_path(value, *, base, name):
    """Resolve a path relative to its config file, preserving interpreter and binary symlinks."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty path")
    return Path(os.path.abspath(base / Path(value).expanduser()))


def resolve_document_paths(value, *, base):
    """Anchor declared document paths before inheritance or worker-file relocation."""

    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key in {"schema", "parameters", "result_schema", "input_schema", "output_schema"}:
            # Tool/model schemas may themselves declare a field named instructions_file.
            result[key] = item
        elif key == "task_overrides_file" and item is not None:
            result[key] = str(resolve_config_path(item, base=base, name=key))
        elif key in {"instructions_file", "tool_instructions_file", "prompt_file"}:
            result[key] = resolve_prompt_path(item, base=base)
        elif key == "prompt_files" and isinstance(item, dict):
            result[key] = {
                name: resolve_prompt_path(source, base=base) for name, source in item.items()
            }
        elif key == "system_prompt_files" and isinstance(item, list):
            result[key] = [resolve_prompt_path(source, base=base) for source in item]
        else:
            result[key] = resolve_document_paths(item, base=base)
    return result
