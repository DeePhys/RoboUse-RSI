"""Build owned services from configuration without starting them."""

from openrsi.config.services import parse_services
from openrsi.integrations.registry import builtin_registry
from openrsi.runtime.services.core import ServiceRuntime


def build_services(config, registry=None):
    definitions, bindings = parse_services(config.services, config.bindings)
    return ServiceRuntime(definitions, bindings, registry or builtin_registry())
