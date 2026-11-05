"""Validate model annotations before they enter the exemplar corpus."""

import json
import re


def prepare_annotation(text, *, kind="repair"):
    match = re.search(r"\{.*\}", text, re.S)
    value = json.loads(match.group(0) if match else text)
    fields = ("diag_pass", "note_pass", "note_fault", "note_after")
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError("Annotation must contain exactly four commentary fields")
    checked = fields[1:] if kind == "pass" else fields
    bad = [
        key
        for key in fields
        if not isinstance(value.get(key), str) or (key in checked and re.search(r"\d", value[key]))
    ]
    return {**value, "approved": False, "auto_reject": bad}
