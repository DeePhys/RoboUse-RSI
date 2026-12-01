"""Chat protocol facade backed by canonical memory units, never a disk transcript."""

import json
from copy import deepcopy
from uuid import uuid4

from robouse_rsi.context.memory.definition.unit import (
    Execution,
    MemoryUnit,
    ObservationRef,
    Provenance,
)
from robouse_rsi.context.memory.storage.units import MemoryStore
from robouse_rsi.context.protocols.chat import ChatMessageProtocol


class ConversationMemory:
    def __init__(self, messages=(), *, source="conversation"):
        self.store = MemoryStore()
        self.protocol = ChatMessageProtocol()
        self.source = source
        self.episode_id = uuid4().hex
        self.step = 0
        self._turn_starts = []
        for message in messages:
            self.append(message)

    def append(self, message):
        index = len(self.store)
        reference = ObservationRef(self.episode_id, self.step, str(index))
        self.store.append(
            MemoryUnit(
                id=f"{self.episode_id}:{index}",
                episode_id=self.episode_id,
                observation_before=reference,
                observation_after=reference,
                events=(self.protocol.decode_message(message),),
                execution=Execution(0, status="context"),
                provenance=Provenance("chat", source=self.source),
            )
        )

    def messages(self):
        return [
            message for unit in self.store.records() for message in self.protocol.encode_unit(unit)
        ]

    def begin_turn(self):
        """Start a selectable interaction; initial instructions stay outside the window."""
        position = len(self)
        if not self._turn_starts or position != self._turn_starts[-1]:
            self._turn_starts.append(position)

    def context(self, selection=None):
        """Render selected complete turns; the active turn and fixed prefix stay intact."""
        from robouse_rsi.context.selection.indices import checked_indices

        messages = self.messages()
        if selection is None or not self._turn_starts:
            return messages
        units = self.store.records()
        bounds = [*self._turn_starts, len(messages)]
        turns = [units[a:b] for a, b in zip(bounds, bounds[1:])]
        selected = set(checked_indices(selection, turns))
        selected.add(len(turns) - 1)
        result = deepcopy(messages[: bounds[0]])
        omitted = []

        def flush_gap():
            if omitted:
                result.append(
                    {
                        "role": "user",
                        "content": "<MEMORY_GAP>"
                        + json.dumps(
                            {
                                "omitted_turn_indices": omitted,
                                "notice": "Intermediate dialogue is omitted; do not infer continuity or task success.",
                            }
                        )
                        + "</MEMORY_GAP>",
                    }
                )
                omitted.clear()

        for i in range(len(turns)):
            if i in selected:
                flush_gap()
                result.extend(deepcopy(messages[bounds[i] : bounds[i + 1]]))
            else:
                omitted.append(i)
        flush_gap()
        return result

    def __iter__(self):
        return iter(self.messages())

    def __len__(self):
        return len(self.store)

    def __getitem__(self, index):
        return self.messages()[index]
