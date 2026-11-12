"""Normalize public provider message shapes for dataset consumers; retain original logs."""

import json
from copy import deepcopy


def anthropic_request(request):
    """Messages request to the common dialogue shape, without dropping tool/image content.

    Cache hints are transport metadata. Signed thinking is retained in an explicit
    field, never passed off as a visible assistant answer. Unknown content fails
    closed so exporters cannot claim a complete conversation.
    """
    messages = []
    system = request.get("system", [])
    if isinstance(system, str):
        messages.append({"role": "system", "content": system})
    elif system:
        if any(x.get("type") != "text" for x in system):
            return None
        messages.append({"role": "system", "content": "\n\n".join(x["text"] for x in system)})
    for message in request.get("messages", []):
        content = message.get("content", [])
        if isinstance(content, str):
            messages.append({"role": message["role"], "content": content})
            continue
        parts = []
        calls = []
        thinking = []

        def flush():
            if parts or calls or thinking:
                messages.append(
                    {
                        "role": message["role"],
                        "content": deepcopy(parts) or None,
                        **({"tool_calls": deepcopy(calls)} if calls else {}),
                        **({"thinking_blocks": deepcopy(thinking)} if thinking else {}),
                    }
                )
                parts.clear()
                calls.clear()
                thinking.clear()

        for block in content:
            kind = block.get("type")
            if kind == "text":
                parts.append({"type": "text", "text": block["text"]})
            elif kind == "image":
                source = block.get("source", {})
                if source.get("type") != "base64":
                    return None
                parts.append(
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{source['media_type']};base64,{source['data']}"
                        },
                    }
                )
            elif kind == "tool_use":
                calls.append(
                    {
                        "id": block["id"],
                        "type": "function",
                        "function": {
                            "name": block["name"],
                            "arguments": json.dumps(block["input"], ensure_ascii=False),
                        },
                    }
                )
            elif kind == "tool_result":
                flush()
                output = block.get("content", "")
                if not isinstance(output, str):
                    if any(x.get("type") != "text" for x in output):
                        return None
                    output = "\n".join(x["text"] for x in output)
                messages.append(
                    {"role": "tool", "tool_call_id": block["tool_use_id"], "content": output}
                )
            elif kind in ("thinking", "redacted_thinking"):
                thinking.append(deepcopy(block))
            else:
                return None
        flush()
    tools = [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": deepcopy(t["input_schema"]),
            },
        }
        for t in request.get("tools", [])
    ]
    return messages, {"tools": tools} if tools else {}
