"""Episode facades: one canonical store, explicit benchmark and context protocols."""

from uuid import uuid4

from robouse_rsi.context.memory.definition.interaction import Interaction, InteractionSelector
from robouse_rsi.context.memory.definition.unit import ObservationRef, UnitView
from robouse_rsi.context.memory.ingestion.interaction import prepare_interaction
from robouse_rsi.context.memory.storage.units import MemoryStore
from robouse_rsi.context.memory.trajectory import TrajectoryMemory
from robouse_rsi.context.protocols.encoding import encode_context
from robouse_rsi.context.protocols.interaction import (
    RoboUseRSIInteractionProtocol,
    StructuredContextProtocol,
)


class EpisodeInteractionMemory:
    def __init__(
        self, selector: InteractionSelector, capacity: int, *, benchmark_protocol=None
    ) -> None:
        if capacity < 0:
            raise ValueError("memory capacity must be nonnegative")
        self.selector = selector
        self.capacity = capacity
        self.benchmark_protocol = benchmark_protocol or RoboUseRSIInteractionProtocol()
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
        return tuple(self._interaction(unit) for unit in self.store.records())

    def _interaction(self, unit):
        return self.benchmark_protocol.encode_interaction(
            unit,
            self.store.observation(unit.observation_before),
            self.store.observation(unit.observation_after),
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
        self.benchmark_protocol = benchmark_protocol or RoboUseRSIInteractionProtocol()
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
        return self._selected_interactions(self.live.context_view(self.store.latest_step))

    def _selected_interactions(self, view):
        return tuple(
            self._interaction(entry.unit) for entry in view.entries if isinstance(entry, UnitView)
        )

    def decision_history(self, observation):
        """Produce both policy inputs from one selection, including for stateful selectors."""
        view = self.context_view(observation)
        return self._selected_interactions(view), self._render(view, observation)

    def context_view(self, observation):
        return self.live.context_view(observation.step)

    def context_items(self, observation):
        return self._render(self.context_view(observation), observation)

    def _render(self, view, observation):
        current = ObservationRef(self.episode_id, observation.step)

        def resolve(reference):
            if reference == current:
                return self.benchmark_protocol.observation(observation)
            return self.store.observation(reference)

        items, _ = encode_context(view, self.context_protocol, resolve)
        return tuple(items)
