"""Expose a knowledge store to any tool caller, independently of code execution."""

from robouse_rsi.core.decisions import Capability, ToolOutcome
from robouse_rsi.utils.validation.schema import object_schema


def register_knowledge_tools(tools, knowledge, *, publication="agent"):
    if publication not in ("agent", "external"):
        raise ValueError("Invalid publication owner")
    tools.register(
        Capability("knowledge.read", "Read the current Skills and Lessons.", object_schema({})),
        lambda a, c: ToolOutcome("completed", data={"files": knowledge.files()}),
    )
    if knowledge.access != "write":
        return

    def write(arguments, context):
        revision = knowledge.write(arguments["path"], arguments["content"])
        return ToolOutcome("completed", data={"written": arguments["path"], **revision})

    tools.register(
        Capability(
            "knowledge.write",
            "Save a Skill or Lesson.",
            object_schema(
                {"path": {"type": "string"}, "content": {"type": "string"}},
                ("path", "content"),
            ),
        ),
        write,
    )
    if publication == "agent":
        tools.register(
            Capability(
                "knowledge.freeze",
                "Publish an immutable Skills/Lessons snapshot.",
                object_schema({}),
            ),
            lambda a, c: ToolOutcome("completed", data=knowledge.freeze()),
        )
