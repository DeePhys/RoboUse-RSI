import json
import re
from pathlib import Path

from robouse_rsi.context.assembly.attempts import attempts_text


def _load(path: str):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return None


def _inner(record):
    """act_/replan_ files wrap the model's JSON as a string under "result"."""
    if isinstance(record, dict) and isinstance(record.get("result"), str):
        match = re.search(r"\{.*\}", record["result"], re.S)
        if match:
            try:
                return json.loads(match.group(0))
            except Exception:
                return {"note": record["result"][-300:]}
    return record if isinstance(record, dict) else {}


def load_attempts(directory, window, next_attempt):
    directory = Path(directory)
    attempts = []
    for attempt in range(1, next_attempt):
        files = sorted(
            directory.glob(f"plan_w{window}_a{attempt}_r*.json"),
            key=lambda path: int(re.search(r"_r(\d+)\.json$", path.name).group(1)),
        )
        segments = []
        for path in files:
            number = int(re.search(r"_r(\d+)\.json$", path.name).group(1))
            suffix = f"w{window}_a{attempt}_r{number}.json"
            segments.append(
                {
                    "segment": number,
                    "plan": _load(path) or [],
                    "execution": _load(directory / ("exec_" + suffix)) or {},
                    "judgment": _inner(_load(directory / ("act_" + suffix))),
                }
            )
        if segments:
            attempts.append({"attempt": attempt, "segments": segments})
    return attempts


def ledger(directory, window, next_attempt):
    return attempts_text(load_attempts(directory, window, next_attempt))
