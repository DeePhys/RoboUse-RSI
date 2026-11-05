"""Capability interaction facade over the canonical store and existing selectors."""

from copy import deepcopy
from uuid import uuid4

from openrsi.components.memory.definition.unit import ObservationRef
from openrsi.components.memory.management.units import MemoryStore
from openrsi.components.memory.memory_in.interaction import prepare_interaction
from openrsi.components.memory.memory_out.trajectory import FullTrajectoryView
from openrsi.components.memory.memory_out.units import encode_context
from openrsi.components.memory.protocols.capabilities import CapabilityProtocol
from openrsi.components.memory.protocols.interaction import observation_resource


class ToolMemory:
    def __init__(self, selection=None, *, input_protocol=None, output_protocol=None):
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
