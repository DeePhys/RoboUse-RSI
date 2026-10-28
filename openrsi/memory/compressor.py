"""Compact old Qwen turns and summarize concrete recovery attempts.

This is text/image retention, not an extra LLM or a learned memory model. Its
retention policy follows the existing ``agent.qwen_call._trim`` implementation.
"""
from copy import deepcopy
from pathlib import Path


def compress_messages(messages: list[dict], *, keep_recent_turns: int = 3) -> list[dict]:
    """Preserve the first turn and recent turns; shorten old middle messages."""
    if keep_recent_turns < 1:
        raise ValueError("keep_recent_turns must be at least one")
    result = deepcopy(messages)
    if len(result) <= 2 + 2 * keep_recent_turns:
        return result
    end = len(result) - 2 * keep_recent_turns
    for message in result[2:end]:
        content = message.get("content", "")
        if message.get("role") == "user":
            text = (" ".join(part.get("text", "") for part in content
                             if isinstance(part, dict) and part.get("type") == "text")
                    if isinstance(content, list) else str(content))
            message["content"] = [{"type": "text", "text": text[:1500]}]
        else:
            message["content"] = str(content)[:1200]
    return result


def summarize_attempts(cell_dir: str | Path, window: int, next_attempt: int) -> str:
    """Build the same failed-attempt ledger the judge driver uses when replanning."""
    from .attempt_ledger import ledger
    return ledger(str(cell_dir), window, next_attempt)
