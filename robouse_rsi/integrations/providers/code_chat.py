"""HTTP transport for code-policy conversations; no execution or disk ownership."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

Transport = Callable[[str, dict[str, Any], float], tuple[int, Any]]


def httpx_transport(api_key: str | None) -> Transport:
    """The default transport: a scoped ``httpx`` client, bearer auth, JSON in and out."""

    import httpx

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    def post(url: str, body: dict[str, Any], timeout_s: float) -> tuple[int, Any]:
        with httpx.Client(headers=headers, timeout=timeout_s, trust_env=True) as client:
            response = client.post(url, json=body)
        try:
            payload: Any = response.json()
        except ValueError:
            payload = response.text
        return response.status_code, payload

    return post


def codex_transport(*, model, effort, directory):
    """Adapt signed-in, tool-free JSON inference to the cells dialogue contract.

    The host retains the complete logical history and executes python/finish.
    This is a local provider adapter, not an HTTP service or a native tool call.
    """
    from robouse_rsi.integrations.providers.tool_codex import CodexAgentClient

    client = CodexAgentClient(
        config={"model": model, "reasoning_effort": effort, "timeout_s": 120, "hard_timeout_s": 0},
        env={"L3_INSPECT_CODEX_DIR": str(directory)},
    )

    def post(url, body, timeout_s):
        client.timeout_s = timeout_s
        return 200, client.complete(body["messages"], body["tools"])

    return post
