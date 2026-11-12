"""UI labels over the shared dialogue grouping used by saved reading files."""

from openrsi.evaluation.records.conversations import conversations as group_conversations
from openrsi.ui.conversation_context import interaction_context
from openrsi.ui.presentation import OPERATIONS, ROLES


def conversations(rows, presenter, execution=None):
    result = group_conversations(
        rows, presenter, execution, operation_names=OPERATIONS, role_names=ROLES
    )
    for item in result["items"]:
        item["interaction"].update(interaction_context(item))
    return result
