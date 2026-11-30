# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Small Responses-API boundary used by the generic ICL dialogue."""

from __future__ import annotations

from copy import deepcopy
from urllib.parse import urlparse

RESPONSES = "responses"


def validate_api_mode(value: object) -> str:
    if value != RESPONSES:
        raise ValueError("The minimal release supports only api_mode=responses")
    return RESPONSES


def validate_endpoint(api_mode: str, endpoint: object) -> str:
    validate_api_mode(api_mode)
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise ValueError("ASTRA_ENDPOINT must be a non-empty Responses API URL")
    parsed = urlparse(endpoint)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("ASTRA_ENDPOINT must be an absolute HTTP(S) URL")
    if not parsed.path.rstrip("/").endswith("/responses"):
        raise ValueError("Responses API endpoint must end in /responses")
    return endpoint


def to_wire_payload(payload: dict, api_mode: str) -> dict:
    validate_api_mode(api_mode)
    result = deepcopy(payload)
    for position in result.pop("cache_boundaries", []):
        i, j = position["input_index"], position["content_index"]
        if type(i) is not int or type(j) is not int or i < 0 or j < 0:
            raise ValueError("Cache positions must be nonnegative integers")
        block = result["input"][i]["content"][j]
        if block.get("type") != "input_text":
            raise ValueError("Cache boundaries must point to text")
        block["prompt_cache_breakpoint"] = {"mode": "explicit"}
    return result


def from_wire_response(response: dict, api_mode: str) -> dict:
    validate_api_mode(api_mode)
    if not isinstance(response, dict):
        raise ValueError("Responses API returned a non-object payload")
    return response


def provider_cache_usage(usage: object) -> dict:
    """Normalize optional cache accounting without inventing missing values."""
    if not isinstance(usage, dict):
        usage = {}
    input_tokens = usage.get("input_tokens")
    details = usage.get("input_tokens_details")
    cached_tokens = details.get("cached_tokens") if isinstance(details, dict) else None
    cache_write_tokens = details.get("cache_write_tokens") if isinstance(details, dict) else None
    valid = (
        type(input_tokens) is int
        and input_tokens >= 0
        and type(cached_tokens) is int
        and cached_tokens >= 0
    )
    return {
        "input_tokens": input_tokens if type(input_tokens) is int else None,
        "cached_tokens": cached_tokens if type(cached_tokens) is int else None,
        "cache_write_tokens": cache_write_tokens if type(cache_write_tokens) is int else None,
        "cache_reporting_valid": valid,
    }


def canonical_tool_history(outputs):
    """Replay portable input fields, retaining opaque reasoning items untouched.

    Portable continuation avoids optional response metadata. A replay passed with
    these fields omitted, but later first-turn TLS failures ruled out a proven
    causal diagnosis of gateway incompatibility.
    call_id is the action/result linkage; the output item id is not that linkage.
    Original response items remain in exchanges.jsonl for audit.
    """
    items = deepcopy(outputs)
    for item in items:
        if item.get("type") == "function_call":
            item.pop("id", None)
            item.pop("status", None)
    return items


def without_reasoning_replay(payload):
    """Drop rejected opaque reasoning while preserving observable dialogue state.

    Function calls, execution receipts, observations, and the request to return
    encrypted reasoning on future responses remain intact. This is deliberately
    a rebuilt payload, not an identical retry of provider-rejected ciphertext.
    """
    recovered = deepcopy(payload)
    inputs = recovered.get("input")
    if not isinstance(inputs, list):
        return recovered, 0
    kept = [
        item for item in inputs if not isinstance(item, dict) or item.get("type") != "reasoning"
    ]
    removed = len(inputs) - len(kept)
    if "cache_boundaries" in recovered:
        remap = {}
        for old_index, item in enumerate(inputs):
            if not isinstance(item, dict) or item.get("type") != "reasoning":
                remap[old_index] = len(remap)
        recovered["cache_boundaries"] = [
            {**position, "input_index": remap[position["input_index"]]}
            for position in recovered["cache_boundaries"]
            if position["input_index"] in remap
        ]
    recovered["input"] = kept
    return recovered, removed
