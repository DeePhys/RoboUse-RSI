"""Write an isolated run directory; upstream owns its native artifacts."""

import hashlib
import json
from pathlib import Path


def write_json(path: Path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def prepare_run(output: Path, description: dict) -> Path:
    output.mkdir(parents=True, exist_ok=False)
    profile_path = output / "profile.json"
    write_json(profile_path, description["profile"])
    description = dict(
        description, profile_sha256=hashlib.sha256(profile_path.read_bytes()).hexdigest()
    )
    write_json(output / "method.json", description)
    return profile_path
