"""Synthetic memory used only to test storage and retrieval contracts."""


def sample_memory():
    return (
        {
            "id": "synthetic-entry",
            "scope": "global",
            "kind": "strategy",
            "title": "Synthetic mug sample",
            "applies_when": "Test-only mug query",
            "symptom": ["mug", "test"],
            "evidence": {"cells": ["synthetic_s0"], "attempts": 1},
            "confidence": "single-shot",
            "related": [],
        },
        """Synthetic content, not a robot strategy.

**Why:**
Exercise publication and retrieval.

**How to apply:**
Read this entry in a unit test.

**Falsify:**
The test asserts a different result.
""",
    )
