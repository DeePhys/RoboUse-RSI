"""Load one explicitly selected, trusted Python extension."""

from importlib import import_module


def canonical_factory_path(path):
    """Resolve context factory names stored in pre-migration experiment configs."""
    if path.startswith("robouse_rsi.memory.selection."):
        return path.replace("robouse_rsi.memory.selection.", "robouse_rsi.context.selection.", 1)
    module, separator, attribute = path.partition(":")
    modules = {
        "robouse_rsi.memory.context.working": "robouse_rsi.context.working",
        "robouse_rsi.memory.context.model": "robouse_rsi.context.selection.model",
        "robouse_rsi.memory.context.builder": "robouse_rsi.context.assembly.builder",
    }
    return modules.get(module, module) + separator + attribute


def load_factory(path):
    if not isinstance(path, str):
        raise ValueError("Factory must be a package.module:attribute string")
    module, separator, attribute = canonical_factory_path(path).partition(":")
    if (
        not separator
        or not attribute.isidentifier()
        or not all(part.isidentifier() for part in module.split("."))
    ):
        raise ValueError("Factory must have the form package.module:attribute")
    factory = getattr(import_module(module), attribute, None)
    if not callable(factory):
        raise ValueError(f"Factory is not callable: {path}")
    return factory
