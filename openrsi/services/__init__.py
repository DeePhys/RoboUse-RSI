"""Transport-independent services and functional role bindings."""

from openrsi.services.adapters import builtin_registry
from openrsi.services.core import (
    AdapterRegistry,
    CallContext,
    RoleBinding,
    RoleClient,
    ServiceRuntime,
    ServiceSpec,
)

__all__ = [
    "AdapterRegistry",
    "CallContext",
    "RoleBinding",
    "RoleClient",
    "ServiceRuntime",
    "ServiceSpec",
    "builtin_registry",
]
