"""Load validated experience documents with explicit scopes, without rendering prompts."""

from pathlib import Path

from robouse_rsi.context.memory.definition import schema
from robouse_rsi.context.memory.definition.query import MemoryEntry, MemoryScope
from robouse_rsi.context.memory.definition.unit import TypedContent


def load_experiences(root):
    root = Path(root)
    result = []
    seen = set()
    for pattern, level in (
        ("global/*.md", "global"),
        ("tasks/*/*.md", "task"),
        ("task_classes/*/*.md", "task_class"),
    ):
        for path in sorted(root.glob(pattern)):
            metadata, body = schema.split_frontmatter(path)
            schema.validate_leaf(path)
            key = "" if level == "global" else path.parent.name
            scope = MemoryScope(level, key)
            if metadata["scope"] != level or metadata.get("scope_key", "") != key:
                raise schema.SchemaError(f"Scope does not match document location: {path}")
            identity = (scope, metadata["id"])
            if identity in seen:
                raise schema.SchemaError(f"Duplicate experience: {identity}")
            seen.add(identity)
            result.append(
                MemoryEntry(
                    metadata["id"],
                    scope,
                    TypedContent("experience/v1", {"metadata": metadata, "body": body}),
                    str(path),
                )
            )
    return tuple(result)
