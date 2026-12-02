"""Expose a task delegate as a tool with a bounded input schema."""

from robouse_rsi.config.delegation import validate_delegates as validate_delegates
from robouse_rsi.core.decisions import Capability


def register_delegate_tool(tools, definition, handler):
    tools.register(
        Capability(
            definition["name"],
            definition["description"],
            {
                "type": "object",
                "properties": {"task": {"type": "string", "minLength": 1}},
                "required": ["task"],
                "additionalProperties": False,
            },
            definition.get("effect", "motion"),
        ),
        handler,
    )


def register_delegates(config, services, tools, robot):
    """Entry point retained for existing Python assembly recipes."""
    from robouse_rsi.orchestration.assembly.delegation import register_delegates as assemble

    assemble(config, services, tools, robot)
