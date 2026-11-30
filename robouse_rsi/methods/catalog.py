"""Discover method recipes and copy their local extensions without copying the core."""

import json
import keyword
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.method import load_method

METHODS_ROOT = Path(__file__).parent
METHOD_ALIASES = {
    "roboicl": "robo_icl",
    "roboprobe": "robo_probe",
    "pyrualean": "pyrua_lean",
    "hexashell": "hexa_shell",
    "emerge": "emerge_policy",
}


def _document(directory, stem):
    """Use one source per document; retain support for existing JSON method packages."""
    paths = [directory / f"{stem}{suffix}" for suffix in (".yaml", ".yml", ".json")]
    found = [path for path in paths if path.is_file()]
    if len(found) > 1:
        raise ValueError(f"Keep only one {stem} configuration in {directory}")
    if not found:
        raise FileNotFoundError(paths[0])
    return found[0]


def _rewrite_scalars(path, changes):
    """Rebind copied scalar values without discarding YAML comments or formatting."""
    if not changes:
        return
    if path.suffix == ".json":
        data = load_mapping(path)
        for keys, value in changes.items():
            parent = data
            for key in keys[:-1]:
                parent = parent[key]
            parent[keys[-1]] = value
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        return

    import yaml

    text = path.read_text(encoding="utf-8")
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    edits = []
    for keys, value in changes.items():
        node = root
        for key in keys:
            node = next(item for name, item in node.value if name.value == key)
        if not isinstance(node, yaml.ScalarNode):
            raise ValueError(f"Expected a scalar at {'.'.join(keys)} in {path}")
        start, end = node.start_mark.index, node.end_mark.index
        replacement = json.dumps(value, ensure_ascii=False)
        if text[start:end].endswith("\n"):
            replacement += "\n"
        edits.append((start, end, replacement))
    for start, end, value in sorted(edits, reverse=True):
        text = text[:start] + value + text[end:]
    path.write_text(text, encoding="utf-8")


@dataclass(frozen=True)
class MethodDescription:
    name: str
    title: str
    description: str
    directory: Path

    @property
    def settings_path(self):
        return _document(self.directory, "settings")

    def arguments(self):
        return ["methods", "run", self.name]


def describe(name, *, root=METHODS_ROOT):
    if not name.isidentifier() or keyword.iskeyword(name):
        raise ValueError("Method name must be a Python identifier")
    directory = root / name
    if not directory.exists() and name in METHOD_ALIASES:
        name = METHOD_ALIASES[name]
        directory = root / name
    settings_path = _document(directory, "settings")
    metadata = load_mapping(settings_path).get("method")
    if metadata is None:
        metadata = load_mapping(_document(directory, "method"))
    if (
        not isinstance(metadata, dict)
        or set(metadata) != {"title", "description"}
        or not all(isinstance(value, str) and value.strip() for value in metadata.values())
    ):
        raise ValueError("Method metadata requires a title and description")
    load_method(settings_path)
    return MethodDescription(name, metadata["title"], metadata["description"], directory)


def available(*, root=METHODS_ROOT):
    directories = {
        path.parent for path in root.glob("*/method.*") if path.suffix in {".yaml", ".yml", ".json"}
    }
    directories.update(
        path.parent for path in root.glob("*/settings.yaml") if "method" in load_mapping(path)
    )
    return tuple(describe(directory.name, root=root) for directory in sorted(directories))


def create(name, *, source="harness_vla", root=METHODS_ROOT):
    """Copy settings and method-owned Python, rebinding only this method's imports."""
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", name) or keyword.iskeyword(name):
        raise ValueError("Choose a lowercase snake_case method name, such as my_method")
    if name in METHOD_ALIASES:
        raise ValueError(f"{name} is a reserved alias for {METHOD_ALIASES[name]}")
    template = describe(source).directory
    source = template.name
    destination = root / name
    destination.mkdir()
    try:
        shutil.copytree(
            template,
            destination,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        for path in destination.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".json", ".yaml", ".yml", ".md"}:
                text = path.read_text().replace(
                    f"robouse_rsi.methods.{source}.", f"robouse_rsi.methods.{name}."
                )
                path.write_text(text.replace(f"methods/{source}", f"methods/{name}"))
        settings_path = _document(destination, "settings")
        settings = load_mapping(settings_path)
        if "extends" in settings:
            target = os.path.abspath(template / settings["extends"])
            _rewrite_scalars(
                settings_path, {("extends",): os.path.relpath(target, destination.absolute())}
            )
        runtime_path = _document(destination, "runtime")
        runtime = load_mapping(runtime_path)
        changes = {}
        if "experiment" in runtime:
            changes[("experiment", "method")] = name
        for key in ("python", "cwd", "policy_python", "sam3_checkpoint"):
            value = runtime.get(key)
            if isinstance(value, str) and value and not Path(value).expanduser().is_absolute():
                if key != "python" or "/" in value:
                    target = os.path.abspath(template / value)
                    changes[(key,)] = os.path.relpath(target, destination.absolute())
        _rewrite_scalars(runtime_path, changes)
        metadata = {
            "title": name,
            "description": f"Method based on {source}; configure or extend its components.",
        }
        if "method" in settings:
            _rewrite_scalars(
                settings_path, {("method", key): value for key, value in metadata.items()}
            )
        else:
            _rewrite_scalars(
                _document(destination, "method"), {(key,): value for key, value in metadata.items()}
            )
    except BaseException:
        shutil.rmtree(destination)
        raise
    return destination
