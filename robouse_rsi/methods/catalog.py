import json
import keyword
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.method import load_method
from robouse_rsi.config.method.sections import document_path

METHODS_ROOT = Path(__file__).parent


def _rewrite_scalars(path, changes):
    """Rebind copied scalar values without discarding YAML comments or formatting."""
    if not changes:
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
        return self.directory / "settings.yaml"

    def arguments(self):
        return ["methods", "run", self.name]


def describe(name, *, root=METHODS_ROOT):
    if not name.isidentifier() or keyword.iskeyword(name):
        raise ValueError("Method name must be a Python identifier")
    directory = root / name
    settings_path = directory / "settings.yaml"
    metadata = load_mapping(settings_path).get("method")
    if (
        not isinstance(metadata, dict)
        or set(metadata) != {"title", "description"}
        or not all(isinstance(value, str) and value.strip() for value in metadata.values())
    ):
        raise ValueError("Method metadata requires a title and description")
    load_method(settings_path)
    return MethodDescription(name, metadata["title"], metadata["description"], directory)


def available(*, root=METHODS_ROOT):
    return tuple(
        describe(path.parent.name, root=root) for path in sorted(root.glob("*/settings.yaml"))
    )


def _rebind_runtime_paths(template, destination, name):
    """Keep the copied method pointing to the original interpreters and assets."""
    runtime_path = destination / "runtime.yaml"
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


def create(name, *, source="harness_vla", root=METHODS_ROOT):
    """Copy settings and method-owned Python, rebinding only this method's imports."""
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", name) or keyword.iskeyword(name):
        raise ValueError("Choose a lowercase snake_case method name, such as my_method")
    if (METHODS_ROOT / f"{name}.py").is_file() or (root / f"{name}.py").is_file():
        raise ValueError(f"{name} conflicts with a Python module in the methods package")
    source_root = root if (root / source).is_dir() else METHODS_ROOT
    template = describe(source, root=source_root).directory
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
        references = re.compile(rf"(robouse_rsi\.methods\.|methods/){re.escape(source)}(?![\w-])")
        for path in destination.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".json", ".yaml", ".yml", ".md"}:
                text = path.read_text(encoding="utf-8")
                rebound = references.sub(rf"\g<1>{name}", text)
                if rebound != text:
                    path.write_text(rebound, encoding="utf-8")
        settings_path = destination / "settings.yaml"
        settings = load_mapping(settings_path)
        parent = settings.get("extends")
        if parent:
            target = document_path(parent, template).resolve()
            copied_target = document_path(parent, destination).resolve()
            if copied_target != target and not target.is_relative_to(template.resolve()):
                _rewrite_scalars(
                    settings_path, {("extends",): os.path.relpath(target, destination)}
                )
        _rebind_runtime_paths(template, destination, name)
        metadata = {
            "title": name,
            "description": f"Method based on {source}; configure or extend its components.",
        }
        _rewrite_scalars(settings_path, {("method", key): value for key, value in metadata.items()})
    except BaseException:
        shutil.rmtree(destination)
        raise
    return destination
