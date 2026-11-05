"""Chat protocol facade backed by canonical memory units, never a disk transcript."""

from uuid import uuid4

from openrsi.components.memory.definition.unit import (
    Execution,
    MemoryEvent,
    MemoryUnit,
    ObservationRef,
    Provenance,
    TypedContent,
)
from openrsi.components.memory.management.units import MemoryStore


class ConversationMemory:
    def __init__(self, messages=()):
        self.store = MemoryStore()
        self.episode_id = uuid4().hex
        self.step = 0
        for message in messages:
            self.append(message)

    def append(self, message):
        index = len(self.store.records())
        reference = ObservationRef(self.episode_id, self.step, str(index))
        role = message.get("role")
        kind = "proposal" if role == "assistant" else "feedback" if role == "tool" else "annotation"
        self.store.append(
            MemoryUnit(
                id=f"{self.episode_id}:{index}",
                episode_id=self.episode_id,
                observation_before=reference,
                observation_after=reference,
                events=(MemoryEvent(kind, TypedContent("chat.message.v1", message)),),
                execution=Execution(0, status="context"),
                provenance=Provenance("chat", source="motion_planning"),
            )
        )

    def messages(self):
        return [unit.events[0].content.data for unit in self.store.records()]

    def __iter__(self):
        return iter(self.messages())

    def __len__(self):
        return len(self.store.records())

    def __getitem__(self, index):
        return self.messages()[index]
