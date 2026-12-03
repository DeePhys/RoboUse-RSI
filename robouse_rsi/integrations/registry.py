from collections.abc import Callable

from robouse_rsi.core.services import ServiceAdapter, ServiceSpec


class AdapterRegistry:
    """Build service adapters by name from the factories registered in this runtime."""

    def __init__(self) -> None:
        self._factories: dict[str, Callable[[ServiceSpec], ServiceAdapter]] = {}

    def register(self, name: str, factory: Callable[[ServiceSpec], ServiceAdapter]) -> None:
        if name in self._factories:
            raise ValueError(f"adapter already registered: {name}")
        self._factories[name] = factory

    def create(self, spec: ServiceSpec) -> ServiceAdapter:
        if spec.adapter not in self._factories:
            raise ValueError(f"unknown service adapter: {spec.adapter}")
        return self._factories[spec.adapter](spec)


def builtin_registry():
    from robouse_rsi.integrations.benchmarks.service import BenchmarkAdapter
    from robouse_rsi.integrations.models.http import LocalPi05Adapter, PolicyHTTPAdapter
    from robouse_rsi.integrations.models.sam3_transformers import TransformersSam3Adapter
    from robouse_rsi.integrations.models.segmentation import Sam3Adapter
    from robouse_rsi.integrations.models.service import LocalPolicyAdapter, PolicyAdapter
    from robouse_rsi.integrations.providers.chat import ChatAdapter
    from robouse_rsi.integrations.providers.codex import CodexActionAdapter
    from robouse_rsi.integrations.providers.codex_structured import CodexStructuredAdapter
    from robouse_rsi.integrations.providers.file_relay import FileRelayAdapter
    from robouse_rsi.integrations.providers.judge import JudgeAdapter
    from robouse_rsi.integrations.providers.native_session import NativeSessionAdapter
    from robouse_rsi.integrations.providers.structured_chat import StructuredChatAdapter
    from robouse_rsi.integrations.providers.structured_responses import StructuredResponsesAdapter
    from robouse_rsi.integrations.roboscope.service import RoboScopePolicyAdapter
    from robouse_rsi.integrations.transport.local_adapter import LocalAdapter
    from robouse_rsi.integrations.transport.service import RPCAdapter

    registry = AdapterRegistry()
    for name, adapter in {
        "file_relay": FileRelayAdapter,
        "chat_http": ChatAdapter,
        "sam3": Sam3Adapter,
        "sam3_transformers": TransformersSam3Adapter,
        "local_adapter": LocalAdapter,
        "structured_chat": StructuredChatAdapter,
        "structured_responses": StructuredResponsesAdapter,
        "codex_actions": CodexActionAdapter,
        "codex_structured": CodexStructuredAdapter,
        "native_session": NativeSessionAdapter,
        "judge": JudgeAdapter,
        "policy_http": PolicyHTTPAdapter,
        "local_pi05": LocalPi05Adapter,
        "policy_rpc": PolicyAdapter,
        "local_policy": LocalPolicyAdapter,
        "roboscope_policy": RoboScopePolicyAdapter,
        "benchmark": BenchmarkAdapter,
        "http_rpc": RPCAdapter,
    }.items():
        registry.register(name, adapter)
    return registry
