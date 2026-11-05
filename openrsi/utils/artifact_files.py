"""Pure formatting and content classification for content-addressed files."""

import base64
import hashlib
import json
from pathlib import Path


def pretty_json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def json_document(text):
    """Read complete, unambiguous JSON or JSONL text as a formatted JSON view."""

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def constant(value):
        raise ValueError(f"Invalid JSON constant: {value}")

    def parse(document):
        value = json.loads(document, object_pairs_hook=pairs, parse_constant=constant)
        json.dumps(value, allow_nan=False)
        if not isinstance(value, (dict, list)):
            raise ValueError("Not a structured document")
        return value

    try:
        return parse(text)
    except (ValueError, UnicodeError):
        pass
    try:
        lines = [line for line in text.splitlines() if line.strip()]
        return [parse(line) for line in lines] if len(lines) > 1 else None
    except (ValueError, UnicodeError):
        return None


def raster_suffix(data):
    """Recognize supported raster bytes, independent of the transport encoding."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    return None


def decode_base64_image(value):
    """Decode canonical Base64 rasters only; exact string reconstruction is required."""
    try:
        raw = value.encode("ascii") if isinstance(value, str) else value
        if not raw.startswith((b"iVBORw0KGgo", b"/9j/", b"UklGR")):
            return None
        decoded = base64.b64decode(raw, validate=True)
        suffix = raster_suffix(decoded)
        if suffix and base64.b64encode(decoded) == raw:
            return decoded, suffix
    except (ValueError, UnicodeError):
        pass
    return None


def artifact_file(data, suffix, *, group=None):
    """Return final bytes and path; digest always describes the final file bytes."""
    if not suffix.startswith(".") or "/" in suffix or "\\" in suffix:
        raise ValueError("Invalid artifact suffix")
    if suffix == ".json":
        data = pretty_json(json.loads(data))
    if group is None:
        image_suffix = raster_suffix(data)
        if image_suffix:
            group, suffix = "images", image_suffix
        else:
            group = {
                ".json": "json",
                ".png": "images",
                ".jpg": "images",
                ".jpeg": "images",
                ".webp": "images",
                ".npy": "arrays",
                ".txt": "text",
                ".patch": "code",
            }.get(suffix, "binary")
    if group not in {"json", "images", "arrays", "text", "text/originals", "code", "binary"}:
        raise ValueError("Invalid artifact group")
    digest = hashlib.sha256(data).hexdigest()
    return data, Path("artifacts") / group / (digest + suffix)
