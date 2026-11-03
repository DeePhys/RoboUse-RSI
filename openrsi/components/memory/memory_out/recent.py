"""Select recent complete interactions without mutating stored evidence."""

from openrsi.components.memory.memory_out.trajectory import FullTrajectoryView


class RecentInteractionView:
    """An interaction window; deliberately not a provider-message/token compactor."""

    def __init__(self, count=20):
        if type(count) is not int or count < 1:
            raise ValueError("Recent history count must be positive")
        self.count = count

    def configure(self, maximum=None):
        pass

    def build(self, records, current_step, episode_id, *, start_step=0):
        kept = tuple(records)[-self.count :]
        return FullTrajectoryView().build(
            kept,
            current_step,
            episode_id,
            start_step=kept[0].start if kept else start_step,
        )
