"""Credential redaction for persisted diagnostics and interaction metadata."""

import re
from dataclasses import fields, is_dataclass
from pathlib import Path

import numpy as np

_SECRET = re.compile(
    r"^(authorization|proxy.authorization|api.key|access.token|refresh.token|password|secret|token)$",
    re.I,
)
_TOKEN = re.compile(r"(?:sk-(?:proj-)?[A-Za-z0-9_-]{32,}|gh[pousr]_[A-Za-z0-9]{30,}|Bearer\s+\S+)")


def redact(value):
    if is_dataclass(value) and not isinstance(value, type):
        value = {f.name: getattr(value, f.name) for f in fields(value)}
    if isinstance(value, dict):
        return {
            str(k): "[REDACTED]" if _SECRET.match(str(k)) else redact(v) for k, v in value.items()
        }
    if isinstance(value, (tuple, list)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return _TOKEN.sub("[REDACTED]", value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, np.generic):
        return value.item()
    return value
