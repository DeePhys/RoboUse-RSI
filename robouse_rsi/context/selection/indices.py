"""Select complete records by stable, zero-based sequence numbers."""

from dataclasses import replace

from robouse_rsi.context.selection.sparse import SparseTrajectoryView


class IndexSelection:
    def __init__(self, keep=None, skip=(), retain_latest=True):
        for name, values in (("keep", keep), ("skip", skip)):
            if values is not None and (
                not isinstance(values, (list, tuple))
                or any(type(value) is not int or value < 0 for value in values)
            ):
                raise ValueError(f"{name} must contain nonnegative integer indices")
        if type(retain_latest) is not bool:
            raise ValueError("retain_latest must be boolean")
        self.keep = None if keep is None else frozenset(keep)
        self.skip = frozenset(skip or ())
        self.retain_latest = retain_latest

    def select_indices(self, records):
        """Skip wins over keep; retain_latest protects the final available record."""
        indices = [
            i
            for i in range(len(records))
            if (self.keep is None or i in self.keep) and i not in self.skip
        ]
        if records and self.retain_latest and len(records) - 1 not in indices:
            indices.append(len(records) - 1)
        return indices


def checked_indices(selection, records):
    indices = list(selection.select_indices(records))
    if any(type(i) is not int or not 0 <= i < len(records) for i in indices) or indices != sorted(
        set(indices)
    ):
        raise ValueError("Memory selection must return unique, ordered, in-range indices")
    return indices


class IndexedTrajectoryView(SparseTrajectoryView):
    """Apply index selection to executed trajectory segments; retain correction pairs."""

    def __init__(self, keep=None, skip=(), retain_latest=True):
        self.selection = IndexSelection(keep, skip, retain_latest=False)
        if type(retain_latest) is not bool:
            raise ValueError("retain_latest must be boolean")
        self.retain_latest = retain_latest

    def select(self, records):
        segments = super().select(records)
        selected = set(checked_indices(self.selection, segments))
        return [replace(segment, retained=i in selected) for i, segment in enumerate(segments)]
