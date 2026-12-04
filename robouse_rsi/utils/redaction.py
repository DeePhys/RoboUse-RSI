import re
from dataclasses import fields, is_dataclass
from pathlib import Path

import numpy as np

# Match credential fields at a name boundary, including provider prefixes.
_FIELD = (
    r"(?<![a-z0-9])(?:authorization|api[_.-]?key|access[_.-]?(?:key(?:[_.-]?id)?|token)|"
    r"(?:refresh|auth|session|bearer)[_.-]?token|private[_.-]?key|client[_.-]?secret|"
    r"password|passwd|secret(?:[_.-]?(?:access[_.-]?)?key)?|token)"
)
_SECRET = re.compile(_FIELD + r"$", re.I)
_ASSIGNMENT = re.compile(_FIELD + r"""["']?(?:\s*\])?[ \t]*[:=]""", re.I)
_TOKEN = re.compile(
    r"sk-(?:proj-)?[A-Za-z0-9_-]{16,}|(?:gh[pousr]_|github_pat_|hf_|glpat-)[A-Za-z0-9_-]{16,}"
    r"|(?i:Bearer)[ \t]+[^\s,;]+"
)
_PRIVATE_KEY = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")
_URL_PASSWORD = re.compile(r"://[^\s/:@]+:[^\s/@]+@")


def contains_credentials(text: str) -> bool:
    """Check source text before storing it, including multiline credential assignments."""
    return bool(
        _ASSIGNMENT.search(text)
        or _PRIVATE_KEY.search(text)
        or _TOKEN.search(text)
        or _URL_PASSWORD.search(text)
    )


def redact(value):
    if is_dataclass(value) and not isinstance(value, type):
        value = {f.name: getattr(value, f.name) for f in fields(value)}
    if isinstance(value, dict):
        return {
            str(k): "[REDACTED]" if _SECRET.search(str(k)) else redact(v) for k, v in value.items()
        }
    if isinstance(value, (tuple, list)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        # Assignments may contain quoted or multiline values. Withhold the whole field.
        if _ASSIGNMENT.search(value) or _PRIVATE_KEY.search(value):
            return "[REDACTED]"
        return _TOKEN.sub("[REDACTED]", _URL_PASSWORD.sub("://[REDACTED]@", value))
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, np.generic):
        return value.item()
    return value
