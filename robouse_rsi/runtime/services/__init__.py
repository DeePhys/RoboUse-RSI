"""Transport-independent services and functional role bindings."""

from robouse_rsi.core.services import AdapterRegistry, CallContext, RoleBinding, ServiceSpec
from robouse_rsi.integrations.registry import builtin_registry
from robouse_rsi.runtime.services.core import RoleClient, ServiceRuntime

__all__ = [
    "AdapterRegistry",
    "CallContext",
    "RoleBinding",
    "RoleClient",
    "ServiceRuntime",
    "ServiceSpec",
    "builtin_registry",
]
