"""Select recent complete interactions without mutating stored evidence."""

from robouse_rsi.context.selection.trajectory import FullTrajectoryView


class RecentInteractionView:
    """An interaction window; deliberately not a provider-message/token compactor."""

    def __init__(self, count=20):
        self.validate_count(count)
        self.count = count

    @staticmethod
    def validate_count(count):
        if type(count) is not int or count < 1:
            raise ValueError("Recent history count must be positive")

    def configure(self, maximum=None):
        """The fixed interaction count is independent of the episode step budget."""

    def build(self, records, current_step, episode_id, *, start_step=0):
        kept = tuple(records)[-self.count :]
        return FullTrajectoryView().build(
            kept,
            current_step,
            episode_id,
            start_step=kept[0].start if kept else start_step,
        )
