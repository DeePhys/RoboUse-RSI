"""Resolve editable prompt documents from a config directory or installed package."""

import re
from pathlib import Path

from robouse_rsi.utils.paths import package_resource


def read_prompt(value, *, base=None):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Prompt source must be a nonempty path")
    source = Path(value).expanduser()
    if source.parts[:2] in (("robouse_rsi", "methods"), ("robouse_rsi", "config")):
        source = package_resource(".".join(source.parts[:2]), *source.parts[2:])
    elif not source.is_absolute() and base is not None:
        source = Path(base) / source
    # Previously exported recipes may still reference the old bundled prompt paths.
    old_prompts = Path(__file__).parent / "prompts"
    if source.is_relative_to(old_prompts) and not source.is_file():
        parts = source.relative_to(old_prompts).parts
        moved = {
            "emerge": ("emerge_policy", "prompts", "skills"),
            "roboprobe": ("robo_probe", "prompts", "tasks"),
        }
        if parts and parts[0] in moved:
            source = package_resource("robouse_rsi.methods", *moved[parts[0]], *parts[1:])
    return source.read_text(encoding="utf-8")


def instructions_from_file(settings, *, base=None):
    values = dict(settings)
    if "instructions_file" in values:
        source = values.pop("instructions_file")
        if source is not None:
            if "instructions" in values:
                raise ValueError("Choose instructions or instructions_file")
            values["instructions"] = read_prompt(source, base=base)
    return values


def prompt_files(values, *, defaults, base=None):
    """Validate named sources; null or omitted entries use the component defaults."""
    values = {} if values is None else values
    if not isinstance(values, dict) or set(values) - set(defaults):
        raise ValueError(f"prompt_files supports {sorted(defaults)}")
    result = dict(defaults)
    for name, source in values.items():
        if source is not None:
            if not isinstance(source, str) or not source.strip():
                raise ValueError(f"prompt_files.{name} must be a nonempty path or null")
            result[name] = source
    for source in result.values():
        read_prompt(source, base=base)
    return result


def validate_prompt_files(values):
    """Check documents before launching a worker; role names belong to its policy."""
    if not isinstance(values, dict):
        raise ValueError("prompt_files must be an object")
    for name, source in values.items():
        if not isinstance(name, str) or not name:
            raise ValueError("Prompt names must be nonempty strings")
        if source is not None:
            read_prompt(source)
    return values


def resolve_prompt_paths(value, *, base):
    """Anchor declared document paths before inheritance or worker-file relocation."""

    def path(source):
        if source is None:
            return None
        if not isinstance(source, str) or not source.strip():
            raise ValueError("Prompt source must be a nonempty path or null")
        parsed = Path(source).expanduser()
        if parsed.is_absolute() or parsed.parts[:2] in (
            ("robouse_rsi", "methods"),
            ("robouse_rsi", "config"),
        ):
            return str(parsed)
        return str((Path(base) / parsed).absolute())

    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key in {"schema", "parameters", "result_schema", "input_schema", "output_schema"}:
            # Tool/model schemas may themselves declare a field named instructions_file.
            result[key] = item
        elif key in {"instructions_file", "tool_instructions_file", "prompt_file"}:
            result[key] = path(item)
        elif key == "prompt_files" and isinstance(item, dict):
            result[key] = {name: path(source) for name, source in item.items()}
        elif key == "system_prompt_files" and isinstance(item, list):
            result[key] = [path(source) for source in item]
        else:
            result[key] = resolve_prompt_paths(item, base=base)
    return result


def render_prompt(source, values=None, *, base=None):
    """Replace named {{slots}} once, leaving JSON and code braces untouched."""
    text = read_prompt(source, base=base).rstrip()
    values = {} if values is None else values

    def replace(match):
        name = match.group(1)
        if name not in values:
            raise ValueError(f"Unknown prompt placeholder {name!r} in {source}")
        return str(values[name])

    return re.sub(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}", replace, text)
