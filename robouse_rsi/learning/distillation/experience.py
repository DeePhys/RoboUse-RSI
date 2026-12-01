"""Experience extraction via an injected model, without storage side effects."""

import json

from robouse_rsi.context.protocols.layered_files import LayeredFileProtocol, safe_name
from robouse_rsi.learning.validation import draft_schema, validate_drafts


class ExperienceDistiller:
    def __init__(self, generate, *, instructions="", protocol=None):
        self.generate = generate
        self.instructions = instructions
        self.protocol = protocol or LayeredFileProtocol()

    def extract(self, evidence, *, cell, images=(), **options):
        safe_name(cell)
        schema = draft_schema()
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
        return validate_drafts(value, cell=cell, protocol=self.protocol)
