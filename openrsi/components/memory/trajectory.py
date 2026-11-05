"""Generic trajectory memory; full history by default, explicit anchored sampling."""

from copy import deepcopy
from uuid import uuid4

from openrsi.components.memory.management.units import MemoryStore
from openrsi.components.memory.memory_in.trajectory import prepare_record
from openrsi.components.memory.memory_out.trajectory import (
    AnchoredTrajectoryView,
    FullTrajectoryView,
)
from openrsi.components.memory.memory_out.units import encode_context
from openrsi.components.memory.protocols.tool_calls import ToolCallProtocol


class TrajectoryMemory:
    def __init__(self, *, selection=None, input_protocol=None, output_protocol=None):
        self.store = MemoryStore()
        self.input_protocol = input_protocol or ToolCallProtocol()
        self.output_protocol = output_protocol or ToolCallProtocol()
        self.output = selection or FullTrajectoryView()
        self.episode_id = uuid4().hex

    @property
    def count(self):
        return self.output.count

    @property
    def capacity(self):
        return self.count

    @property
    def fallback_interval(self):
        return self.output.fallback_interval

    @property
    def retain_latest(self):
        return self.output.retain_latest

    @property
    def anchors(self):
        return self.output.anchors

    def configure(self, maximum=None):
        if self.store and self.output.schedule(maximum) != self.anchors:
            raise ValueError("cannot change anchor schedule after capture")
        self.output.configure(maximum)

    @property
    def stats(self):
        return self.output.stats(self.store.records())

    def snapshot(self):
        return self.stats

    def records(self):
        return self.store.records()

    def reset(self, maximum=None):
        self.output.configure(maximum)
        self.store.reset()
        self.episode_id = uuid4().hex

    def capture(self, start, end, items, summary=None):
        if type(start) is not int or type(end) is not int or not 0 <= start <= end:
            raise ValueError("capture bounds must be nonnegative ordered integers")
        # Preserve upstream capture semantics: zero-step attempts stay in its tail.
        # Native episode ingestion stores them directly as ordinary MemoryUnits.
        if start == end:
            return False
        unit = prepare_record(
            start,
            end,
            items,
            summary,
            protocol=self.input_protocol,
            episode_id=self.episode_id,
            unit_id=f"{self.episode_id}:{start}:{end}",
        )
        self.store.append(unit)
        return self.output.retains(unit)

    def context_view(self, current_step):
        return self.output.build(self.store.records(), current_step, self.episode_id)

    def render(self, initial_observation, current_step, observation_fn, tail=None):
        return self.render_with_frontier(initial_observation, current_step, observation_fn, tail)[0]

    def render_with_frontier(self, initial_observation, current_step, observation_fn, tail=None):
        def resolve(reference):
            value = initial_observation if reference.step == 0 else observation_fn(reference.step)
            return self.input_protocol.observation(value, reference)

        items, stable = encode_context(
            self.context_view(current_step), self.output_protocol, resolve
        )
        # Uncommitted provider messages belong to the request, not to durable memory.
        items.extend(deepcopy(list(tail or ())))
        return items, stable


class AnchoredTrajectoryMemory(TrajectoryMemory):
    """Select fixed anchors and optionally the latest chunk, rendering omissions as GAPs."""

    def __init__(
        self,
        count=5,
        fallback_interval=210,
        retain_latest=False,
        *,
        input_protocol=None,
        output_protocol=None,
    ):
        super().__init__(
            selection=AnchoredTrajectoryView(count, fallback_interval, retain_latest),
            input_protocol=input_protocol,
            output_protocol=output_protocol,
        )
