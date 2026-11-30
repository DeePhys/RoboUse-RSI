"""Validated launch recipes; command syntax remains owned by CLI handlers."""

import math
import os
import re
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.method_experiment import document_path
from robouse_rsi.utils.paths import PROJECT_ROOT


def _scalar(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError("Arguments must be strings or finite numbers")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Arguments must be finite")
    if "\x00" in str(value):
        raise ValueError("Arguments cannot contain NUL")
    return str(value)


def _options(values):
    if not isinstance(values, dict):
        raise ValueError("options must be a mapping")
    result = {}
    for key, value in values.items():
        if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]*", key):
            raise ValueError("Option names must be bare names such as action_horizon")
        key = key.replace("_", "-")
        if key in result:
            raise ValueError(f"Duplicate option spelling: {key}")
        if value is not None and not isinstance(value, bool):
            if isinstance(value, list):
                if not value:
                    raise ValueError(f"Option {key} cannot be an empty list")
                for item in value:
                    _scalar(item)
            else:
                _scalar(value)
        result[key] = value
    return result


@dataclass(frozen=True)
class LaunchConfig:
    command: tuple[str, ...]
    arguments: tuple[str, ...]
    options: dict
    python: str
    cwd: Path

    @classmethod
    def load(cls, path, *, overrides=None):
        source = Path(path).expanduser()
        if not source.is_absolute() and not source.exists():
            source = document_path(str(source), Path.cwd())
        source = source.resolve()
        data = load_mapping(source)
        if "components" in data or "extends" in data or data.get("schema_version") in (2, 3):
            from robouse_rsi.config.method import prepare_method

            data = prepare_method(source).config
        unknown = set(data) - {"version", "command", "arguments", "options", "python", "cwd"}
        if unknown:
            raise ValueError(f"Unknown launch fields: {sorted(unknown)}")
        if type(data.get("version", 1)) is not int or data.get("version", 1) != 1:
            raise ValueError("Launch version must be 1")
        command = data.get("command")
        if isinstance(command, str):
            command = shlex.split(command)
        if (
            not isinstance(command, list)
            or not command
            or not all(isinstance(x, str) and x for x in command)
        ):
            raise ValueError("command must name an RoboUse-RSI command, e.g. [serve, policy]")
        arguments = data.get("arguments", [])
        if not isinstance(arguments, list):
            raise ValueError("arguments must be a list of positional arguments")
        options = _options(data.get("options", {}))
        options.update(_options(overrides or {}))
        python = data.get("python", sys.executable)
        if not isinstance(python, str) or not python or "\x00" in python:
            raise ValueError("python must be one executable path/name, not a shell command")
        explicit_path = "/" in python
        python = str(Path(python).expanduser())
        if explicit_path and not Path(python).is_absolute():
            python = os.path.abspath(source.parent / python)
        cwd = data.get("cwd")
        if cwd is not None and (not isinstance(cwd, str) or not cwd):
            raise ValueError("cwd must be a directory path")
        working = Path(cwd).expanduser() if cwd is not None else PROJECT_ROOT
        if not working.is_absolute():
            working = source.parent / working
        return cls(
            tuple(command), tuple(_scalar(v) for v in arguments), options, python, working.resolve()
        )

    def command_arguments(self):
        result = [*self.command, *self.arguments]
        for name, value in self.options.items():
            if value is None or value is False:
                continue
            if value is True:
                result.append("--" + name)
            elif isinstance(value, list):
                result.extend(["--" + name, *map(_scalar, value)])
            else:
                result.extend(["--" + name, _scalar(value)])
        return result
