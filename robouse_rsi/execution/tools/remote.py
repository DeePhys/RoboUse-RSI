"""JSON-RPC binding for the transport-independent primitive API."""

from robouse_rsi.execution.tools.api import ModelAPI
from robouse_rsi.integrations.transport import json_rpc


def connect_tools(endpoint=json_rpc.DEFAULT_ENDPOINT, *, timeout=1800):
    return ModelAPI(service=json_rpc.JsonRpcService(endpoint, timeout))
