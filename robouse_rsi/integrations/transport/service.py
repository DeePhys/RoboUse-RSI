from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import endpoint, settings


class RPCAdapter(BaseAdapter):
    """Existing RoboUse-RSI HTTP RPC; method names are explicitly allowlisted."""

    def __init__(self, spec):
        self.config = settings(
            spec,
            {"endpoint", "methods", "read_operations", "exclusive", "timeout"},
            {"endpoint", "methods"},
        )
        self.endpoint = endpoint(self.config["endpoint"])
        methods = self.config["methods"]
        if not isinstance(methods, list) or not all(isinstance(m, str) and m for m in methods):
            raise ValueError("RPC methods must be a list of method names")
        self.operations = frozenset(methods)
        self.read_operations = frozenset(self.config.get("read_operations", []))
        if self.read_operations - self.operations:
            raise ValueError("RPC read_operations must be declared methods")
        self.exclusive = bool(self.config.get("exclusive", True))
        self.client = None

    def start(self):
        from robouse_rsi.integrations.transport.http_rpc import HttpRpcClient

        self.client = HttpRpcClient(self.endpoint)

    def ready(self):
        return self.client.call("healthz", timeout_s=2).get("status") == "ok"

    def call(self, operation, payload, options, context):
        return self.client.call(
            operation,
            kwargs={**(payload or {}), **options},
            timeout_s=float(self.config.get("timeout", 1800)),
        )

    def close(self):
        # Attached remote services are not owned by this runtime.
        self.client = None
