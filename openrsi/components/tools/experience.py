"""Schema definitions for on-demand experience and run-artifact access."""

from openrsi.core.decisions import Capability, ToolOutcome


def object_schema(properties, required=()):
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": list(required),
    }


def register_experience_tools(registry, access):
    text = {"type": "string"}
    definitions = (
        (
            "read_text_file",
            "Read experience or an artifact. Use memory/ or output/ paths.",
            object_schema(
                {"path": text, "max_chars": {"type": "integer", "minimum": 1, "maximum": 1000000}},
                ("path",),
            ),
            access.read,
        ),
        (
            "write_text_file",
            "Save an artifact or an exploration draft. Published experience is read-only.",
            object_schema({"path": text, "content": text}, ("path", "content")),
            access.write,
        ),
        (
            "list_dir",
            "List accessible experience or run artifacts.",
            object_schema({"path": text}),
            access.list,
        ),
    )
    for name, description, schema, handler in definitions:
        # 'read' means zero physical steps, including artifact-only writes.
        registry.register(
            Capability(name, description, schema),
            lambda arguments, context, handler=handler: ToolOutcome(
                "completed", data=handler(**arguments)
            ),
        )
