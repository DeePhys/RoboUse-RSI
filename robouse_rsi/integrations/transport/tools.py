"""JSON-RPC binding for the transport-independent primitive API."""

from robouse_rsi.execution.tools.api import ModelAPI
from robouse_rsi.integrations.transport import json_rpc


class _RPCService:
    def __init__(self, endpoint, timeout):
        self.endpoint, self.timeout = endpoint, timeout

    def call(self, payload, *, operation):
        return json_rpc.call(self.endpoint, operation, timeout=self.timeout, **payload)


def connect_tools(endpoint=json_rpc.DEFAULT_ENDPOINT, *, timeout=1800):
    return ModelAPI(service=_RPCService(endpoint, timeout))
