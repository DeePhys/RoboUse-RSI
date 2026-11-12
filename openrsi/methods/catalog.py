"""Read method descriptions and create an editable local method package."""

import json
import keyword
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from openrsi.config.documents import load_mapping

METHODS_ROOT = Path(__file__).parent


@dataclass(frozen=True)
class MethodDescription:
    name: str
    title: str
    description: str
    command: tuple[str, ...]
    config_option: str
    directory: Path

    @property
    def settings_path(self) -> Path:
        return self.directory / "settings.json"

    def arguments(self) -> list[str]:
        return [*self.command, self.config_option, str(self.settings_path)]


def describe(name: str, *, root: Path = METHODS_ROOT) -> MethodDescription:
    if not name.isidentifier() or keyword.iskeyword(name):
        raise ValueError("Method name must be a Python identifier, such as my_method")
    directory = root / name
    data = load_mapping(directory / "method.json")
    required = {"title", "description", "command", "config_option"}
    if set(data) != required:
        raise ValueError(f"{name}/method.json requires {sorted(required)}")
    if any(
        not isinstance(data[key], str) or not data[key].strip() for key in required - {"command"}
    ):
        raise ValueError(f"Method description fields must be nonempty strings: {name}")
    command = data["command"]
    if (
        not isinstance(command, list)
        or not command
        or not all(isinstance(part, str) and part for part in command)
    ):
        raise ValueError(f"Method command must be a nonempty string list: {name}")
    if not data["config_option"].startswith("--"):
        raise ValueError(f"Method config_option must name a CLI flag: {name}")
    load_mapping(directory / "settings.json")
    return MethodDescription(
        name, data["title"], data["description"], tuple(command), data["config_option"], directory
    )


def available(*, root: Path = METHODS_ROOT) -> tuple[MethodDescription, ...]:
    return tuple(
        describe(path.parent.name, root=root) for path in sorted(root.glob("*/method.json"))
    )


def create(name: str, *, source: str = "example", root: Path = METHODS_ROOT) -> Path:
    """Copy a component preset; preserve its runner and relative resource locations."""
    if not name.isidentifier() or keyword.iskeyword(name) or name.startswith("_"):
        raise ValueError("Choose a public Python identifier, such as my_method")
    template = describe(source).directory
    if any(path.name != "__init__.py" for path in template.rglob("*.py")):
        raise ValueError(
            "Copy a settings-only preset; custom Python extensions need explicit ports"
        )
    destination = root / name
    destination.mkdir()  # Refuse collisions before copying any file.
    try:
        for filename in ("__init__.py", "settings.json", "method.json", "README.md"):
            shutil.copyfile(template / filename, destination / filename)
        settings = load_mapping(destination / "settings.json")
        if "experiment" in settings:
            settings["experiment"]["method"] = name
        # These are the fields whose loaders resolve paths relative to the config file.
        # Launch options and agent corpus paths are relative to the working directory.
        path_fields = (
            ("python", "cwd") if "command" in settings else ("policy_python", "sam3_checkpoint")
        )
        for key in path_fields:
            value = settings.get(key)
            if not isinstance(value, str) or not value or Path(value).expanduser().is_absolute():
                continue
            if key == "python" and "/" not in value:
                continue
            # Resolving symlinks here would replace a venv interpreter with its base Python.
            target = os.path.abspath(template / value)
            settings[key] = os.path.relpath(target, destination.absolute())
        (destination / "settings.json").write_text(
            json.dumps(settings, indent=2) + "\n", encoding="utf-8"
        )
        metadata = load_mapping(destination / "method.json")
        metadata["title"] = name
        metadata["description"] = f"Component preset based on {source}; edit settings.json."
        (destination / "method.json").write_text(
            json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
        )
        readme = (destination / "README.md").read_text(encoding="utf-8")
        (destination / "README.md").write_text(
            readme.replace(f"methods/{source}", f"methods/{name}"), encoding="utf-8"
        )
    except BaseException:
        shutil.rmtree(destination)
        raise
    return destination
