"""Lossless chat-message interchange, including code calls and multimodal feedback."""

from copy import deepcopy

from robouse_rsi.context.memory.definition.protocol import UnsupportedMemoryFormat
from robouse_rsi.context.memory.definition.unit import MemoryEvent, TypedContent


class ChatMessageProtocol:
    name = "chat.message.v1"

    def decode_message(self, message):
        if not isinstance(message, dict) or not isinstance(message.get("role"), str):
            raise UnsupportedMemoryFormat("Chat messages require a role and a mapping payload")
        role = message["role"]
        kind = "proposal" if role == "assistant" else "feedback" if role == "tool" else "annotation"
        return MemoryEvent(
            kind, TypedContent(self.name, deepcopy(message)), message.get("tool_call_id", "")
        )

    def encode_unit(self, unit):
        result = []
        for event in unit.events:
            if event.content.schema != self.name:
                raise UnsupportedMemoryFormat(
                    f"Chat renderer cannot encode {event.content.schema}; provide a matching adapter"
                )
            result.append(deepcopy(dict(event.content.data)))
        return result
