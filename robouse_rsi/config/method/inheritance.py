"""Merge method settings across templates, defaults, and local declarations."""

from copy import deepcopy


def merge(base, override, *, remove_null=True):
    """Copy and merge mappings recursively. Lists replace inherited lists. Null can remove keys."""
    result = deepcopy(base)
    for key, value in override.items():
        if value is None and remove_null:
            result.pop(key, None)
        elif isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value, remove_null=remove_null)
        else:
            result[key] = deepcopy(value)
    return result


def merge_recipe_layer(inherited, local, composition):
    """Keep explicit component overrides for application after named components compile."""
    if composition is not None:
        local["composition"] = composition

    overrides = {}
    if "composition" in inherited or composition is not None:
        inherited_overrides = inherited.get("composition", {}).get("overrides", {})
        override_fields = {"agent", "components", "assembly"}
        inline = {key: value for key, value in local.items() if key in override_fields}

        # A null here must survive until the compiled component supplies the value it removes.
        overrides = merge(inherited_overrides, inline, remove_null=False)

    recipe = merge(inherited, local) if inherited else local
    if overrides:
        recipe.setdefault("composition", {})["overrides"] = overrides
    return _omit_empty_sections(recipe)


def _omit_empty_sections(config):
    """Omit null recipe slots, preserving null values inside backend settings."""
    _drop_null_fields(config, ("runtime", "assembly", "agent", "components"))
    components = config.get("components", {})
    for name, component in list(components.items()):
        if component is None:
            del components[name]
        elif isinstance(component, dict):
            _drop_null_fields(component, ("factory", "settings", "experience", "knowledge"))

    agent = config.get("agent")
    if isinstance(agent, dict):
        _drop_null_fields(agent, ("role", "kind", "policy"))

    assembly = config.get("assembly")
    if isinstance(assembly, dict):
        _drop_null_fields(assembly, ("settings",))
    return config


def _drop_null_fields(mapping, fields):
    for key in fields:
        if key in mapping and mapping[key] is None:
            del mapping[key]
