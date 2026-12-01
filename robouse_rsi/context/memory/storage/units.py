"""Protocol-independent storage of MemoryUnit records and observation resources."""

from copy import deepcopy

from robouse_rsi.context.memory.definition.unit import MemoryUnit, ObservationRef, TypedContent


class MemoryStore:
    def __init__(self):
        self._units: list[MemoryUnit] = []
        self._observations: dict[ObservationRef, TypedContent] = {}

    def __bool__(self):
        return bool(self._units)

    def __len__(self):
        return len(self._units)

    @property
    def latest_step(self):
        return self._units[-1].end if self._units else 0

    def append(self, unit: MemoryUnit, observations=()):
        if not isinstance(unit, MemoryUnit):
            raise TypeError("MemoryStore accepts MemoryUnit only")
        for previous in self._units:
            if previous.id == unit.id:
                if previous != unit:
                    raise ValueError("a committed unit cannot be replaced")
                return
        if self._units:
            if unit.episode_id != self._units[-1].episode_id:
                raise ValueError("reset memory before changing episode")
            if unit.start < self._units[-1].end:
                raise ValueError("captured intervals must be chronological and nonoverlapping")
        copied = deepcopy(unit)
        resources = deepcopy(dict(observations))
        for reference, resource in resources.items():
            if reference.episode_id != unit.episode_id or not isinstance(resource, TypedContent):
                raise ValueError("observation resources must be typed and belong to this episode")
        self._units.append(copied)
        self._observations.update(resources)
        # Step lookup selects the latest observation while keyed references retain
        # earlier snapshots (including different feedback at the same action step).
        for reference, resource in resources.items():
            self._observations[ObservationRef(reference.episode_id, reference.step)] = resource

    def records(self):
        return tuple(deepcopy(self._units))

    def observation(self, reference):
        return deepcopy(self._observations[reference])

    def reset(self):
        self._units.clear()
        self._observations.clear()
