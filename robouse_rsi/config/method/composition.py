"""Bind named components to roles and combine their settings into a runner recipe."""

from copy import deepcopy

from robouse_rsi.config.documents import load_mapping, resolve_document_paths
from robouse_rsi.config.method.inheritance import merge
from robouse_rsi.config.method.sections import document_path, lower

ROLES = frozenset({"orchestration", "context", "execution", "evaluation", "learning"})
SECTIONS = frozenset(
    {"agent", "workflow", "memory", "context", "execution", "verification", "learning"}
)
PROTOCOLS = frozenset({"direct", "tool_call", "action_chunk", "delegation", "events"})


def with_component_file(settings, directory):
    """Read component definitions beside a method, resolving its prompt paths at their source."""
    if "components_file" not in settings:
        return settings

    combined_settings = dict(settings)
    component_path = document_path(combined_settings.pop("components_file"), directory)
    document = load_mapping(component_path)
    if set(document) != {"components"} or not isinstance(document["components"], dict):
        raise ValueError(f"{component_path}: expected a components mapping")

    file_components = document["components"]
    inline_components = combined_settings.get("components", {})
    if not isinstance(inline_components, dict):
        raise ValueError("Inline components must be a mapping")
    duplicate_names = inline_components.keys() & file_components.keys()
    if duplicate_names:
        raise ValueError(
            f"Components defined in both settings and {component_path.name}: "
            f"{sorted(duplicate_names)}"
        )

    combined_settings["components"] = {
        **inline_components,
        **resolve_document_paths(file_components, base=component_path.parent),
    }
    return combined_settings


def declaration(config):
    """Keep named definitions unresolved until inheritance and defaults are complete."""
    recipe_settings = deepcopy(config)
    schema_version = recipe_settings.pop("schema_version", None)
    if type(schema_version) is not int or schema_version != 3:
        raise ValueError("Composition schema_version must be 3")
    recipe_settings.pop("method", None)  # Catalog metadata does not affect execution.
    composition = {
        key: recipe_settings.pop(key) for key in ("components", "roles") if key in recipe_settings
    }
    recipe_settings["schema_version"] = 2
    return recipe_settings, composition or None


def compile_composition(recipe):
    """Overlay component settings and explicit overrides, returning the recipe and role bindings."""
    base_recipe = deepcopy(recipe)
    composition = base_recipe.pop("composition", None)
    if composition is None:
        return base_recipe, None
    if not isinstance(composition, dict) or set(composition) - {"components", "roles", "overrides"}:
        raise ValueError("Composition requires components and roles")

    components = composition.get("components", {})
    role_bindings = _resolve_role_bindings(components, composition.get("roles", {}))
    runtime_kind = base_recipe.get("runtime", {}).get("kind")
    compiled_settings, descriptions = _compile_components(components, role_bindings, runtime_kind)

    # Apply compiled components over the base recipe, then explicit method overrides.
    overrides = composition.get("overrides", {})
    resolved_recipe = merge(base_recipe, compiled_settings)
    resolved_recipe = merge(resolved_recipe, overrides)

    plan = {"components": descriptions, "roles": role_bindings}
    if overrides:
        plan["overrides"] = deepcopy(overrides)
    return resolved_recipe, plan


def _compile_components(components, role_bindings, runtime_kind):
    """Translate each named component once and track which settings it owns."""
    roles_by_component = {name: [] for name in components}
    for role, names in role_bindings.items():
        for name in names:
            roles_by_component[name].append(role)

    compiled_settings = {"schema_version": 1}
    setting_owners = {}
    component_descriptions = {}

    for component_name, definition in components.items():
        assigned_roles = roles_by_component[component_name]
        settings = _component_settings(component_name, definition, runtime_kind, assigned_roles)
        runner_sections = lower({"schema_version": 2, **settings}, base=None, kind=runtime_kind)
        _register_setting_owners(component_name, runner_sections, setting_owners)
        compiled_settings = merge(compiled_settings, runner_sections, remove_null=False)

        component_descriptions[component_name] = {
            "implementation": definition["implementation"],
            "protocol": definition["protocol"],
            "roles": assigned_roles,
            "sections": list(settings),
        }

    return compiled_settings, component_descriptions


def _resolve_role_bindings(components, roles):
    if not isinstance(components, dict) or not components:
        raise ValueError("Composition needs named components")
    if not isinstance(roles, dict) or not roles or set(roles) - ROLES:
        raise ValueError(f"Functional roles must be selected from {sorted(ROLES)}")

    bindings = {}
    for role, component_names in roles.items():
        if isinstance(component_names, str):
            component_names = [component_names]
        error = f"{role} must refer to existing components exactly once"
        if not isinstance(component_names, list) or not component_names:
            raise ValueError(error)
        if any(not isinstance(name, str) or name not in components for name in component_names):
            raise ValueError(error)
        if len(set(component_names)) != len(component_names):
            raise ValueError(error)
        bindings[role] = component_names

    bound_components = {name for component_names in bindings.values() for name in component_names}
    unbound_components = set(components) - bound_components
    if unbound_components:
        raise ValueError(f"Unbound components: {sorted(unbound_components)}")
    return bindings


def _component_settings(component_name, definition, runtime_kind, assigned_roles):
    if not isinstance(component_name, str) or not component_name.isidentifier():
        raise ValueError("Component names must be identifiers")
    if not isinstance(definition, dict) or set(definition) - (
        SECTIONS | {"implementation", "protocol"}
    ):
        raise ValueError(f"Invalid definition for component {component_name}")

    implementation = definition.get("implementation")
    protocol = definition.get("protocol")
    if implementation not in ("code", "model") or protocol not in PROTOCOLS:
        raise ValueError(
            f"{component_name} requires implementation code/model and a supported protocol"
        )
    settings = {key: value for key, value in definition.items() if key in SECTIONS}
    if not settings:
        raise ValueError(f"{component_name} must configure a runtime capability")

    _validate_protocol(component_name, definition, runtime_kind)
    unsupported_roles = set(assigned_roles) - _supported_roles(settings, runtime_kind)
    if unsupported_roles:
        raise ValueError(
            f"{component_name} cannot provide roles {sorted(unsupported_roles)} "
            "through its configured interfaces"
        )
    if "agent" in settings and implementation == "code" and not settings["agent"].get("factory"):
        raise ValueError(f"{component_name}: a code agent needs an explicit factory")
    return settings


def _leaf_paths(value, path=()):
    if isinstance(value, dict) and value:
        for key, item in value.items():
            yield from _leaf_paths(item, (*path, key))
    else:
        yield path


def _register_setting_owners(component_name, compiled_settings, setting_owners):
    runtime_settings = {
        key: value for key, value in compiled_settings.items() if key != "schema_version"
    }
    for setting_path in _leaf_paths(runtime_settings):
        for owned_path, owner_name in setting_owners.items():
            # A whole object conflicts with any of its fields, in either insertion order.
            shared_depth = min(len(setting_path), len(owned_path))
            if setting_path[:shared_depth] == owned_path[:shared_depth]:
                field = ".".join(setting_path)
                raise ValueError(
                    f"Components {owner_name} and {component_name} both configure {field}"
                )
        setting_owners[setting_path] = component_name


def _supported_roles(settings, runtime_kind):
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
        if runtime_kind in {"icl", "motion", "native_policy"}:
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


def _validate_protocol(component_name, definition, runtime_kind):
    protocol = definition["protocol"]
    if protocol == "action_chunk" and (
        runtime_kind not in {"icl", "motion"} or "execution" not in definition
    ):
        raise ValueError(f"{component_name}: action_chunk requires an ICL or motion policy backend")

    if protocol == "tool_call":
        native_caller = runtime_kind == "native_policy" and "execution" in definition
        if "agent" not in definition and not native_caller:
            raise ValueError(
                f"{component_name}: tool_call requires an agent or native code-policy caller"
            )

    if protocol == "events" and runtime_kind != "window_supervision":
        raise ValueError(f"{component_name}: events requires the window supervision backend")

    if protocol == "delegation" and not (
        runtime_kind == "agent" and "delegates" in definition.get("execution", {})
    ):
        raise ValueError(f"{component_name}: delegation requires configured agent delegates")
