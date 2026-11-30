"""Editable working context backed by an unchanged interaction archive.

The caller supplies the context-management policy. This object only commits text
revisions, tracks which archived interactions they replace, and builds inputs.
"""

from copy import deepcopy

from robouse_rsi.core.decisions import DecisionInput

TOOL_NAMES = ("context.read", "context.replace", "memory.read")


class WorkingContext:
    def __init__(self, *, memory, services=None, max_chars=24000):
        if type(max_chars) is not int or max_chars < 1:
            raise ValueError("Working context max_chars must be positive")
        if not callable(getattr(memory, "read", None)):
            raise TypeError("Editable context needs an archive with read(start, limit)")
        self.memory = memory
        self.max_chars = max_chars
        self.episode_id = memory.episode_id
        self.content = ""
        self.revision = 0
        self.through = 0

    def _check_episode(self):
        if self.episode_id != self.memory.episode_id:
            self.episode_id = self.memory.episode_id
            self.content, self.revision, self.through = "", 0, 0

    def read(self):
        self._check_episode()
        return {
            "episode_id": self.episode_id,
            "revision": self.revision,
            "content": self.content,
            "through": self.through,
            "available": len(self.memory.units()),
            "max_chars": self.max_chars,
        }

    def replace(self, content, *, episode_id, expected_revision, through):
        """Replace the working document and acknowledge an archive prefix [0, through)."""
        current = self.read()
        if episode_id != self.episode_id:
            raise ValueError("Context edit belongs to a different episode")
        if type(expected_revision) is not int or expected_revision != self.revision:
            raise ValueError("Stale context revision; read the current context before editing")
        if type(through) is not int or not self.through <= through <= current["available"]:
            raise ValueError("Context through must cover an existing, nondecreasing archive prefix")
        if not isinstance(content, str) or len(content) > self.max_chars:
            raise ValueError("Context content must be text within max_chars")
        self.content, self.through = content, through
        self.revision += 1
        return self.read()

    def build(self, *, observation, capabilities, feedback, trigger):
        state = self.read()
        history = [{"kind": "working_context", "source": "caller_authored", **state}]
        pending = self.memory.read(self.through, max(1, state["available"] - self.through))
        for record in pending:
            unit = record["unit"]
            if unit.provenance.source in TOOL_NAMES:
                # Never recursively reinsert documents or archive pages returned by
                # context tools. Their full requests and replies remain in memory.
                history.append(
                    {
                        "kind": "context_operation",
                        "index": record["index"],
                        "call_id": unit.id,
                        "operation": unit.provenance.source,
                        "status": unit.execution.status,
                    }
                )
            else:
                history.append({"kind": "archived_interaction", **record})
        return DecisionInput(
            observation=observation,
            history=tuple(history),
            capabilities=tuple(capabilities),
            feedback=tuple(feedback),
            trigger=deepcopy(trigger),
        )
