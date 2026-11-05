"""HTTP transport for code-policy conversations; no execution or disk ownership."""

from __future__ import annotations

from typing import Any, Callable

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
