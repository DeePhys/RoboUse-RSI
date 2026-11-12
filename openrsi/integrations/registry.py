from openrsi.core.services import AdapterRegistry
from openrsi.integrations.models.http import LocalPi05Adapter, PolicyHTTPAdapter
from openrsi.integrations.providers.chat import ChatAdapter
from openrsi.integrations.providers.judge import JudgeAdapter
from openrsi.integrations.transport.service import RPCAdapter


def builtin_registry():
    from openrsi.integrations.benchmarks.service import BenchmarkAdapter
    from openrsi.integrations.models.sam3_transformers import TransformersSam3Adapter
    from openrsi.integrations.models.segmentation import Sam3Adapter
    from openrsi.integrations.models.service import LocalPolicyAdapter, PolicyAdapter
    from openrsi.integrations.providers.codex import CodexActionAdapter
    from openrsi.integrations.providers.codex_structured import CodexStructuredAdapter
    from openrsi.integrations.providers.file_relay import FileRelayAdapter
    from openrsi.integrations.providers.native_session import NativeSessionAdapter
    from openrsi.integrations.providers.structured_chat import StructuredChatAdapter
    from openrsi.integrations.providers.structured_responses import StructuredResponsesAdapter
    from openrsi.integrations.roboscope.service import RoboScopePolicyAdapter
    from openrsi.integrations.transport.local_adapter import LocalAdapter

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
