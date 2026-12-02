"""Capability interaction facade over the canonical store and existing selectors."""

from copy import deepcopy
from uuid import uuid4

from robouse_rsi.context.memory.definition.selection import MemorySelector
from robouse_rsi.context.memory.definition.unit import ObservationRef
from robouse_rsi.context.memory.ingestion.interaction import prepare_interaction
from robouse_rsi.context.memory.storage.units import MemoryStore
from robouse_rsi.context.protocols.capabilities import CapabilityProtocol
from robouse_rsi.context.protocols.encoding import encode_context
from robouse_rsi.context.protocols.interaction import observation_resource
from robouse_rsi.context.selection.trajectory import FullTrajectoryView


class ToolMemory:
    def __init__(
        self, selection: MemorySelector | None = None, *, input_protocol=None, output_protocol=None
    ):
        self.store = MemoryStore()
        self.selection = selection if selection is not None else FullTrajectoryView()
        self.input_protocol = input_protocol or CapabilityProtocol()
        self.output_protocol = output_protocol or CapabilityProtocol()
        self.reset()

    def reset(self, maximum=None):
        self.store.reset()
        self.episode_id = uuid4().hex
        self.selection.configure(maximum)
        self._traces = {}
        self.start_step = None

    def append(self, result):
        key = result.call.id
        if key in self._traces:
            raise ValueError("Call already committed")
        if self.start_step is None:
            self.start_step = result.before.step
        unit, before, after = prepare_interaction(
            result,
            self.store.latest_step if self.store else self.start_step,
            protocol=self.input_protocol,
            episode_id=self.episode_id,
            unit_id=key,
        )
        self.store.append(
            unit, ((unit.observation_before, before), (unit.observation_after, after))
        )
        self._traces[key] = deepcopy(result.outcome.trace)

    def context(self, observation):
        if self.start_step is None:
            self.start_step = observation.step
        current = ObservationRef(self.episode_id, observation.step)

        def resolve(reference):
            return (
                observation_resource(observation)
                if reference == current
                else self.store.observation(reference)
            )

        view = self.selection.build(
            self.store.records(), observation.step, self.episode_id, start_step=self.start_step
        )
        return tuple(encode_context(view, self.output_protocol, resolve)[0])

    def trace(self, call_id):
        return deepcopy(self._traces[call_id])

    def units(self):
        return self.store.records()

    def read(self, start=0, limit=10, *, include_trace=False):
        """Read original evidence independently of the decision-time selector."""
        from robouse_rsi.context.protocols.interaction import restore_observation

        if type(start) is not int or start < 0 or type(limit) is not int or limit < 1:
            raise ValueError("History requires a nonnegative start and positive limit")
        if type(include_trace) is not bool:
            raise ValueError("include_trace must be boolean")
        records = self.units()
        if start > len(records):
            raise ValueError("History start is past the archive")
        return tuple(
            {
                "index": index,
                "unit": deepcopy(unit),
                "observation_before": restore_observation(
                    self.store.observation(unit.observation_before)
                ),
                "observation_after": restore_observation(
                    self.store.observation(unit.observation_after)
                ),
                **({"trace": self.trace(unit.id)} if include_trace else {}),
            }
            for index, unit in enumerate(records[start : start + limit], start)
        )
