"""RoboProbe history selection. Override select_indices() to change retained turns."""

from robouse_rsi.context.selection.indices import IndexSelection


class HistorySelection(IndexSelection):
    """Keep all turns by default; keep/skip configure a sparse dialogue view.

    A turn contains its observation and complete model/tool exchanges, including
    repairs. Fixed task instructions and the active turn are always preserved
    by ConversationMemory. Image retention is configured separately.
    """
