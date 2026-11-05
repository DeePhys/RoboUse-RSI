"""Transport-independent services and functional role bindings."""

from openrsi.core.services import AdapterRegistry, CallContext, RoleBinding, ServiceSpec
from openrsi.integrations.registry import builtin_registry
from openrsi.runtime.services.core import RoleClient, ServiceRuntime

__all__ = [
    "AdapterRegistry",
    "CallContext",
    "RoleBinding",
    "RoleClient",
    "ServiceRuntime",
    "ServiceSpec",
    "builtin_registry",
]
