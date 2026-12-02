"""Bind functional responsibilities to named implementations without adding calls."""

from copy import deepcopy

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.method.sections import document_path
from robouse_rsi.config.prompt_sources import resolve_prompt_paths

ROLES = frozenset({"orchestration", "context", "execution", "evaluation", "learning"})
SECTIONS = frozenset(
    {"agent", "workflow", "memory", "context", "execution", "verification", "learning"}
)
PROTOCOLS = frozenset({"direct", "tool_call", "action_chunk", "delegation", "events"})


def with_component_file(settings, directory):
    """Read component definitions beside a method, resolving its prompt paths at their source."""
    if "components_file" not in settings:
        return settings
    values = dict(settings)
    path = document_path(values.pop("components_file"), directory)
    document = load_mapping(path)
    if set(document) != {"components"} or not isinstance(document["components"], dict):
        raise ValueError(f"{path}: expected a components mapping")
    local = values.get("components", {})
    if not isinstance(local, dict):
        raise ValueError("Inline components must be a mapping")
    duplicate = local.keys() & document["components"].keys()
    if duplicate:
        raise ValueError(
            f"Components defined in both settings and {path.name}: {sorted(duplicate)}"
        )
    values["components"] = {
        **local,
        **resolve_prompt_paths(document["components"], base=path.parent),
    }
    return values


def declaration(config):
    """Keep named definitions unresolved until inheritance and defaults are complete."""
    values = deepcopy(config)
    if type(values.pop("schema_version", None)) is not int or config["schema_version"] != 3:
        raise ValueError("Composition schema_version must be 3")
    values.pop("method", None)  # Catalog metadata does not affect execution.
    composition = {key: values.pop(key) for key in ("components", "roles") if key in values}
    values["schema_version"] = 2
    return values, composition or None


def _leaves(value, path=()):
    if isinstance(value, dict) and value:
        for key, item in value.items():
            yield from _leaves(item, (*path, key))
    else:
        yield path


def compile_composition(recipe):
    """Compile each implementation once, even when it is bound to several roles.

    The existing backend owns scheduling and effects. Roles are assembly bindings,
    not instructions to execute every node in a new five-stage loop.
    """
    from robouse_rsi.config.method.recipe import merge
    from robouse_rsi.config.method.sections import lower

    recipe = deepcopy(recipe)
    composition = recipe.pop("composition", None)
    if composition is None:
        return recipe, None
    if not isinstance(composition, dict) or set(composition) - {"components", "roles", "overrides"}:
        raise ValueError("Composition requires components and roles")
    components, roles = composition.get("components", {}), composition.get("roles", {})
    if not isinstance(components, dict) or not components:
        raise ValueError("Composition needs named components")
    if not isinstance(roles, dict) or not roles or set(roles) - ROLES:
        raise ValueError(f"Functional roles must be selected from {sorted(ROLES)}")
    bindings = {}
    for role, names in roles.items():
        names = [names] if isinstance(names, str) else names
        if (
            not isinstance(names, list)
            or not names
            or any(not isinstance(name, str) or name not in components for name in names)
            or len(set(names)) != len(names)
        ):
            raise ValueError(f"{role} must refer to existing components exactly once")
        bindings[role] = names
    used = {name for names in bindings.values() for name in names}
    if used != set(components):
        raise ValueError(f"Unbound components: {sorted(set(components) - used)}")
    result = {"schema_version": 1}
    owners = {}
    descriptions = {}
    kind = recipe.get("runtime", {}).get("kind")
    for name, spec in components.items():
        if not isinstance(name, str) or not name.isidentifier():
            raise ValueError("Component names must be identifiers")
        if not isinstance(spec, dict) or set(spec) - (SECTIONS | {"implementation", "protocol"}):
            raise ValueError(f"Invalid definition for component {name}")
        implementation, protocol = spec.get("implementation"), spec.get("protocol")
        if implementation not in ("code", "model") or protocol not in PROTOCOLS:
            raise ValueError(f"{name} requires implementation code/model and a supported protocol")
        settings = {key: value for key, value in spec.items() if key in SECTIONS}
        if not settings:
            raise ValueError(f"{name} must configure a runtime capability")
        _validate_protocol(name, spec, kind)
        assigned = {role for role, names in bindings.items() if name in names}
        supported = _supported_roles(settings, kind)
        if assigned - supported:
            raise ValueError(
                f"{name} cannot provide roles {sorted(assigned - supported)} through its configured interfaces"
            )
        if (
            "agent" in settings
            and implementation == "code"
            and not settings["agent"].get("factory")
        ):
            raise ValueError(f"{name}: a code agent needs an explicit factory")
        # Two implementations may configure different capabilities of one subsystem,
        # but cannot silently compete for the same parameter or whole object.
        compiled = lower({"schema_version": 2, **settings}, base=None, kind=kind)
        runtime_settings = {
            key: value for key, value in compiled.items() if key != "schema_version"
        }
        for path in _leaves(runtime_settings):
            for previous, owner in owners.items():
                if path[: len(previous)] == previous or previous[: len(path)] == path:
                    raise ValueError(
                        f"Components {owner} and {name} both configure {'.'.join(path)}"
                    )
            owners[path] = name
        result = merge(result, compiled, remove_null=False)
        descriptions[name] = {
            "implementation": implementation,
            "protocol": protocol,
            "roles": [role for role, names in bindings.items() if name in names],
            "sections": list(settings),
        }
    # Legacy/flat overrides remain useful for controlled ablations of a named method.
    # Interface presets and method-local overrides use the established merge rules.
    resolved = merge(recipe, result)
    resolved = merge(resolved, composition.get("overrides", {}))
    plan = {"components": descriptions, "roles": bindings}
    if composition.get("overrides"):
        plan["overrides"] = deepcopy(composition["overrides"])
    return resolved, plan


def _supported_roles(settings, kind):
    roles = set()
    if "agent" in settings:
        # A tool agent can plan, manage memory, assess, or update knowledge through
        # its declared tools. Its policy still controls actual access.
        roles.update(ROLES)
    if {"memory", "context"} & settings.keys():
        roles.add("context")
    if "workflow" in settings:
        roles.add("orchestration")
        control = settings["workflow"].get("control", {})
        if "checks" in control:
            roles.add("evaluation")
        if "context" in control:
            roles.add("context")
    if "execution" in settings:
        roles.add("execution")
        if kind in {"icl", "motion", "native_policy"}:
            roles.add("orchestration")
        if {"images_max", "images_low", "context_builder"} & settings["execution"].keys():
            roles.add("context")
    if "verification" in settings:
        roles.update(("evaluation", "orchestration"))
        if "history" in settings["verification"].get("supervision", {}):
            roles.add("context")
    if "learning" in settings:
        roles.update(("learning", "orchestration"))
    return roles


def _validate_protocol(name, spec, kind):
    protocol = spec["protocol"]
    if protocol == "action_chunk" and (kind not in {"icl", "motion"} or "execution" not in spec):
        raise ValueError(f"{name}: action_chunk requires an ICL or motion policy backend")
    if protocol == "tool_call" and not (
        "agent" in spec or kind == "native_policy" and "execution" in spec
    ):
        raise ValueError(f"{name}: tool_call requires an agent or native code-policy caller")
    if protocol == "events" and kind != "window_supervision":
        raise ValueError(f"{name}: events requires the window supervision backend")
    if protocol == "delegation" and not (
        kind == "agent" and "delegates" in spec.get("execution", {})
    ):
        raise ValueError(f"{name}: delegation requires configured agent delegates")
