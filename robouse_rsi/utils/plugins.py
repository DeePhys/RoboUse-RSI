"""Load one explicitly selected, trusted Python extension."""

from importlib import import_module


def load_factory(path):
    if not isinstance(path, str):
        raise ValueError("Factory must be a package.module:attribute string")
    module, separator, attribute = path.partition(":")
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
