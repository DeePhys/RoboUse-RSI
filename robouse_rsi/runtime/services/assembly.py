"""Build owned services from configuration without starting them."""

from robouse_rsi.config.services import parse_services
from robouse_rsi.integrations.registry import builtin_registry
from robouse_rsi.runtime.services.core import ServiceRuntime


def build_services(config, registry=None):
    definitions, bindings = parse_services(config.services, config.bindings)
    return ServiceRuntime(definitions, bindings, registry or builtin_registry())
