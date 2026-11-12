"""Experience extraction via an injected model, without storage side effects."""

import json

from openrsi.memory.protocols.layered_files import LayeredFileProtocol, safe_name
from openrsi.utils.validation.schema import object_schema


class ExperienceDistiller:
    def __init__(self, generate, *, instructions="", protocol=None):
        self.generate = generate
        self.instructions = instructions
        self.protocol = protocol or LayeredFileProtocol()

    def extract(self, evidence, *, cell, images=(), **options):
        safe_name(cell)
        leaf = object_schema(
            {"filename": {"type": "string"}, "content": {"type": "string"}}, ("filename", "content")
        )
        schema = object_schema(
            {
                "drafts": {"type": "array", "items": leaf, "maxItems": 20},
                "summary": {"type": "string"},
            },
            ("drafts", "summary"),
        )
        prompt = (
            self.instructions + "\nDistill reusable experience from actual execution evidence. "
            "The environment verdict is authoritative; an agent finish is not success. "
            "Return no drafts when the evidence is insufficient. Do not invent observations. "
            "Each draft is Markdown with YAML frontmatter: scope (global or task-family), "
            "kind (primitive/perception/strategy/failure/infra), title, applies_when, "
            "confidence=single-shot, evidence.cells containing only this cell, evidence.attempts=1. "
            "For task-family also provide suite, regime, task_id, task_language. "
            "Explain Why, How to apply, and Falsify, with evidence limits. "
            f"Current cell: {cell}.\nEvidence:\n" + json.dumps(evidence, ensure_ascii=False)
        )
        value = self.generate(
            {"prompt": prompt, "images": list(images), "schema": schema}, **options
        )
        import jsonschema

        jsonschema.validate(value, schema)
        seen = set()
        for draft in value["drafts"]:
            name = safe_name(draft["filename"])
            if not name.endswith(".md") or name in seen:
                raise ValueError("Draft filenames must be unique Markdown leaves")
            seen.add(name)
            _, metadata, _ = self.protocol.draft(name, draft["content"])
            if metadata["evidence"]["cells"] != [cell] or metadata["confidence"] != "single-shot":
                raise ValueError(
                    "A new draft must cite only the observed cell, without inflated confidence"
                )
        return value
