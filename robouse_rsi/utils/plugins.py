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


def instantiate_extension(factory, settings, *, requires, **dependencies):
    """Construct an extension and check the operations required by its caller."""
    if settings.keys() & dependencies.keys():
        raise ValueError("Extension settings cannot replace injected dependencies")
    instance = factory(**dependencies, **settings)
    missing = [name for name in requires if not callable(getattr(instance, name, None))]
    if missing:
        raise TypeError(f"Extension must implement {', '.join(missing)}")
    return instance
