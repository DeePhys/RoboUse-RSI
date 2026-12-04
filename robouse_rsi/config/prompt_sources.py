import re
from pathlib import Path

from robouse_rsi.utils.paths import package_resource

_PROMPT_PACKAGES = {"methods", "execution", "orchestration"}


def _is_package_path(path):
    return (
        len(path.parts) >= 2
        and path.parts[0] == "robouse_rsi"
        and path.parts[1] in _PROMPT_PACKAGES
    )


def resolve_prompt_path(source, *, base):
    if source is None:
        return None
    if not isinstance(source, str) or not source.strip():
        raise ValueError("Prompt source must be a nonempty path or null")
    parsed = Path(source).expanduser()
    if parsed.is_absolute() or _is_package_path(parsed):
        return str(parsed)
    return str((Path(base) / parsed).absolute())


def read_prompt(value, *, base=None):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Prompt source must be a nonempty path")
    source = Path(value).expanduser()
    if _is_package_path(source):
        source = package_resource(".".join(source.parts[:2]), *source.parts[2:])
    elif not source.is_absolute() and base is not None:
        source = Path(base) / source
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
