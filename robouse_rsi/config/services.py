"""Parse transport configuration separately from functional role bindings."""

from collections.abc import Mapping

from robouse_rsi.core.services import RoleBinding, ServiceSpec


def parse_services(services, bindings):
    if not isinstance(services, Mapping) or not isinstance(bindings, Mapping):
        raise ValueError("services and bindings must be objects")
    definitions = {}
    roles = {}
    for name, value in services.items():
        if not isinstance(value, Mapping) or set(value) - {"adapter", "settings"}:
            raise ValueError(f"invalid service definition: {name}")
        if not isinstance(value.get("adapter"), str) or not isinstance(
            value.get("settings", {}), Mapping
        ):
            raise ValueError(f"{name}: adapter and settings are required")
        definitions[name] = ServiceSpec(value["adapter"], dict(value.get("settings", {})))
    for name, value in bindings.items():
        if not isinstance(value, Mapping) or set(value) - {
            "service",
            "operation",
            "operations",
            "profile",
        }:
            raise ValueError(f"invalid role binding: {name}")
        if "operation" in value and "operations" in value:
            raise ValueError(f"{name}: use operation or operations")
        operations = value.get("operations", [value.get("operation")])
        if (
            not isinstance(operations, (list, tuple))
            or not operations
            or not all(isinstance(op, str) and op for op in operations)
        ):
            raise ValueError(f"{name}: operations must be a nonempty list of names")
        if value.get("service") not in definitions:
            raise ValueError(f"{name}: unknown service")
        profile = value.get("profile", {})
        if not isinstance(profile, Mapping):
            raise ValueError(f"{name}: profile must be an object")
        roles[name] = RoleBinding(value["service"], tuple(operations), dict(profile))
    return definitions, roles
