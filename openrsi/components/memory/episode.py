"""Episode facades: one canonical store, explicit benchmark and context protocols."""

from uuid import uuid4

from openrsi.components.memory.definition.interaction import Interaction, InteractionSelector
from openrsi.components.memory.definition.unit import ObservationRef, UnitView
from openrsi.components.memory.management.units import MemoryStore
from openrsi.components.memory.memory_in.interaction import prepare_interaction
from openrsi.components.memory.memory_out.trajectory import AnchoredTrajectoryView
from openrsi.components.memory.memory_out.units import encode_context
from openrsi.components.memory.protocols.interaction import (
    OpenRSIInteractionProtocol,
    StructuredContextProtocol,
)
from openrsi.components.memory.trajectory import TrajectoryMemory


class EpisodeInteractionMemory:
    def __init__(
        self, selector: InteractionSelector, capacity: int, *, benchmark_protocol=None
    ) -> None:
        if capacity < 0:
            raise ValueError("memory capacity must be nonnegative")
        self.selector = selector
        self.capacity = capacity
        self.benchmark_protocol = benchmark_protocol or OpenRSIInteractionProtocol()
        self.store = MemoryStore()
        self.episode_id = uuid4().hex
        self._sequence = 0

    def reset(self, maximum=None) -> None:
        self.store.reset()
        self.episode_id = uuid4().hex
        self._sequence = 0

    def append(self, interaction: Interaction) -> None:
        unit, before, after = prepare_interaction(
            interaction,
            self.store.latest_step,
            protocol=self.benchmark_protocol,
            episode_id=self.episode_id,
            unit_id=f"{self.episode_id}:{self._sequence}",
        )
        self.store.append(
            unit, ((unit.observation_before, before), (unit.observation_after, after))
        )
        self._sequence += 1

    def units(self):
        return self.store.records()

    def records(self) -> tuple[Interaction, ...]:
        # Compatibility for monitors/codecs; stored data is always MemoryUnit.
        return tuple(
            self.benchmark_protocol.encode_interaction(
                unit,
                self.store.observation(unit.observation_before),
                self.store.observation(unit.observation_after),
            )
            for unit in self.store.records()
        )

    def context(self) -> tuple[Interaction, ...]:
        return self.selector.select(self.records(), self.capacity)

    def context_items(self, observation):
        return ()


class InteractionMemory(EpisodeInteractionMemory):
    """Basic ICL memory: complete history, with an optional explicit selection policy."""

    def __init__(
        self,
        maximum: int | None = None,
        *,
        selection=None,
        benchmark_protocol=None,
        context_protocol=None,
    ) -> None:
        self.maximum = maximum
        self.benchmark_protocol = benchmark_protocol or OpenRSIInteractionProtocol()
        self.context_protocol = context_protocol or StructuredContextProtocol()
        self.live = TrajectoryMemory(selection=selection, output_protocol=self.context_protocol)
        self.capacity = self.live.capacity
        self.store = self.live.store
        self.reset()

    def reset(self, maximum=None) -> None:
        self.live.reset(self.maximum if maximum is None else maximum)
        self.episode_id = self.live.episode_id
        self._sequence = 0

    def context(self) -> tuple[Interaction, ...]:
        if self.capacity is None:
            return self.records()
        view = self.live.context_view(self.store.latest_step)
        selected = {entry.unit.id for entry in view.entries if isinstance(entry, UnitView)}
        return tuple(
            record for unit, record in zip(self.units(), self.records()) if unit.id in selected
        )

    def context_view(self, observation):
        return self.live.context_view(observation.step)

    def context_items(self, observation):
        current = ObservationRef(self.episode_id, observation.step)

        def resolve(reference):
            if reference == current:
                return self.benchmark_protocol.observation(observation)
            return self.store.observation(reference)

        items, _ = encode_context(self.context_view(observation), self.context_protocol, resolve)
        return tuple(items)


class AnchoredInteractionMemory(InteractionMemory):
    """ICL memory with fixed-anchor sampling and explicit GAPs."""

    def __init__(
        self,
        capacity: int,
        maximum: int | None = None,
        *,
        benchmark_protocol=None,
        context_protocol=None,
    ) -> None:
        super().__init__(
            maximum,
            selection=AnchoredTrajectoryView(capacity, retain_latest=True),
            benchmark_protocol=benchmark_protocol,
            context_protocol=context_protocol,
        )
