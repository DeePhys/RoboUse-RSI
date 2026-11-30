"""Expose working-context operations without deciding when or how to edit."""

from robouse_rsi.core.decisions import Capability, ToolOutcome
from robouse_rsi.memory.context.working import TOOL_NAMES, WorkingContext
from robouse_rsi.utils.validation.schema import object_schema


def context_tool_names(factory):
    return TOOL_NAMES if isinstance(factory, type) and issubclass(factory, WorkingContext) else ()


def register_context_tools(tools, context):
    if not isinstance(context, WorkingContext):
        return

    tools.register(
        Capability(
            "context.read",
            "Read the editable working document and its revision.",
            object_schema({}),
        ),
        lambda a, c: ToolOutcome("completed", data=context.read()),
    )

    def replace(arguments, execution):
        previous = context.read()
        updated = context.replace(**arguments)
        execution.record({"kind": "context.revised", "previous": previous, "updated": updated})
        return ToolOutcome(
            "completed", data={key: value for key, value in updated.items() if key != "content"}
        )

    tools.register(
        Capability(
            "context.replace",
            "Replace your working document, covering archive indices [0, through). "
            "You may summarize, rewrite, reorganize or clear it. This changes future context, "
            "not the original archive, current sensors, task or tool permissions. "
            "Use the current episode_id and revision; unacknowledged interactions remain visible.",
            object_schema(
                {
                    "content": {"type": "string", "maxLength": context.max_chars},
                    "episode_id": {"type": "string"},
                    "expected_revision": {"type": "integer", "minimum": 0},
                    "through": {"type": "integer", "minimum": 0},
                },
                ("content", "episode_id", "expected_revision", "through"),
            ),
        ),
        replace,
    )

    def read_memory(arguments, execution):
        records = context.memory.read(**arguments)
        return ToolOutcome(
            "completed",
            data={
                "records": records,
                "next": arguments.get("start", 0) + len(records),
                "total": len(context.memory.units()),
            },
        )

    tools.register(
        Capability(
            "memory.read",
            "Read original archived interactions, observations and traces by index. "
            "This can recover evidence omitted from the working document. "
            "Set include_trace=true only when detailed child execution is needed.",
            object_schema(
                {
                    "start": {"type": "integer", "minimum": 0},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                    "include_trace": {"type": "boolean"},
                }
            ),
        ),
        read_memory,
    )
