# Copyright 2026 The RPent Authors.
# Licensed under the Apache License, Version 2.0.
# Validation and naming adapted from rpent/memory/manager.py at
# RLinf/RPent 0e406bb96d670d0c18a4cea9a6ea047119661d19.
"""Lossless layered Markdown/audit/recipe interchange.

External file names remain intact; canonical scopes map to RoboUse-RSI scopes.
Plain Markdown is valid input. No evidence or confidence is invented on import.
"""

import re
from pathlib import PurePosixPath

import yaml

from robouse_rsi.context.memory.definition.query import MemoryEntry, MemoryScope
from robouse_rsi.context.memory.definition.unit import TypedContent


def safe_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value):
        raise ValueError(f"Invalid artifact identifier: {value!r}")
    return value


def parse_document(text):
    if not text.startswith("---\n"):
        return {}, text
    parts = text.split("\n---", 1)
    if len(parts) != 2:
        raise ValueError("Unterminated YAML frontmatter")
    try:
        metadata = yaml.safe_load(parts[0][4:])
    except yaml.YAMLError as exc:
        raise ValueError("Invalid YAML frontmatter") from exc
    if not isinstance(metadata, dict):
        raise ValueError("Frontmatter must be a mapping")
    return metadata, parts[1].lstrip("\r\n")


def render_document(metadata, body):
    return "---\n" + yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True) + "---\n" + body


class LayeredFileProtocol:
    directories = {"global": "global", "task_class": "task-family", "task": "task-specific"}

    def merge_evidence(self, old, new):
        old_evidence = old.get("evidence") or {}
        new_evidence = new.get("evidence") or {}
        cells = sorted(set(old_evidence.get("cells", [])) | set(new_evidence.get("cells", [])))
        evidence = {
            **old_evidence,
            "cells": cells,
            "attempts": int(old_evidence.get("attempts") or 0)
            + int(new_evidence.get("attempts") or 0),
        }
        for key in ("solved_seeds", "failed_seeds", "contradicted_by"):
            if key in old_evidence or key in new_evidence:
                evidence[key] = sorted(
                    set(old_evidence.get(key, [])) | set(new_evidence.get(key, []))
                )
        tasks = {str(cell).rsplit("_s", 1)[0] for cell in cells}
        if len(cells) >= 3 and len(tasks) >= 2:
            confidence = "verified"
        elif len(cells) >= 2:
            confidence = "probable"
        else:
            confidence = "single-shot"
        return {**old, "evidence": evidence, "confidence": confidence}

    def decode(self, relative, text):
        path = PurePosixPath(relative)
        scopes_by_directory = {directory: scope for scope, directory in self.directories.items()}
        if len(path.parts) != 2 or path.parts[0] not in scopes_by_directory:
            raise ValueError("Expected a layered memory leaf")
        metadata, body = parse_document(text)
        level = scopes_by_directory[path.parts[0]]
        key = "" if level == "global" else str(metadata.get("scope_key") or path.stem)
        return MemoryEntry(
            path.stem,
            MemoryScope(level, key),
            TypedContent("document/v1", {"metadata": metadata, "body": body, "text": text}),
            str(path),
        )

    def draft(self, filename, text):
        metadata, body = parse_document(text)
        scope = metadata.get("scope")
        if scope not in ("global", "task-family"):
            raise ValueError("Draft scope must be global or task-family")
        if scope == "task-family":
            for key in ("suite", "regime", "task_id", "task_language"):
                if metadata.get(key) in (None, ""):
                    raise ValueError(f"Task-family draft requires {key}")
            identifier = (
                f"task-family_{metadata['suite']}_{metadata['regime']}_t{metadata['task_id']}"
            )
        else:
            if metadata.get("kind") not in (
                "primitive",
                "perception",
                "strategy",
                "failure",
                "infra",
            ):
                raise ValueError("Unknown memory kind")
            for key in ("title", "applies_when"):
                if not str(metadata.get(key, "")).strip():
                    raise ValueError(f"Global draft requires {key}")
            identifier = re.sub(r"_draft$", "", PurePosixPath(filename).stem)
            prefixes = (
                "new_global_",
                "new_task-family_",
                "new_",
                "task-family_",
                "failure_",
                "infra_",
                "perception_",
                "primitive_",
                "strategy_",
            )
            for prefix in prefixes:
                if identifier.startswith(prefix):
                    identifier = identifier[len(prefix) :]
                    break
            identifier = metadata.get("id") or identifier
        safe_name(identifier)
        if metadata.get("confidence") not in ("single-shot", "probable", "verified"):
            raise ValueError("Unknown confidence")
        evidence = metadata.get("evidence")
        if (
            not isinstance(evidence, dict)
            or not isinstance(evidence.get("cells"), list)
            or not evidence["cells"]
        ):
            raise ValueError("Draft requires evidence.cells")
        for cell in evidence["cells"]:
            safe_name(cell)
        metadata["id"] = identifier
        return f"{scope}/{identifier}.md", metadata, body
