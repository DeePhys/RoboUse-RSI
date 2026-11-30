"""Explicit detection settings; legacy environment variables are read only by callers."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from robouse_rsi.config.documents import load_mapping


@lru_cache(maxsize=1)
def defaults():
    return load_mapping(Path(__file__).parent / "defaults/detection.json")


@dataclass(frozen=True)
class ScreeningSettings:
    host: str = defaults()["screen"]["host"]
    ports: tuple[int, ...] = tuple(defaults()["screen"]["ports"])
    model: str = defaults()["screen"]["model"]
    timeout: float = defaults()["screen"]["timeout"]
    retries: int = defaults()["screen"]["retries"]
    threshold: int = defaults()["screen"]["threshold"]
    rule_rows: int = defaults()["screen"]["rule_rows"]
    empty_mm: float = defaults()["screen"]["empty_mm"]
    mug_empty_mm: float = defaults()["screen"]["mug_empty_mm"]
    closed_opening: float = defaults()["screen"]["closed_opening"]
    max_tokens: int = defaults()["screen"]["max_tokens"]
    telemetry_chars: int = defaults()["screen"]["telemetry_chars"]
    task_name: str = ""

    def __post_init__(self):
        if not self.ports or any(type(p) is not int or not 1 <= p <= 65535 for p in self.ports):
            raise ValueError("Screening ports must be nonempty valid port numbers")
        if type(self.threshold) is not int or not 0 <= self.threshold <= 10:
            raise ValueError("Screen threshold must be an integer in 0..10")
        if self.rule_rows < 1 or self.retries < 0 or self.timeout <= 0:
            raise ValueError("Invalid screening window, retries or timeout")

    @classmethod
    def from_environment(cls, environment, **overrides):
        values = (
            load_mapping(environment["ROBOUSE_RSI_DETECTION_CONFIG"])
            if environment.get("ROBOUSE_RSI_DETECTION_CONFIG")
            else {}
        )
        if "ports" in values:
            values["ports"] = tuple(values["ports"])
        for key, variable, convert in (
            ("model", "SCREENER_MODEL", str),
            ("host", "SCREENER_HOST", str),
            ("ports", "QWEN_PORTS", lambda text: tuple(int(p) for p in text.split(","))),
            ("rule_rows", "SCREEN_RULE_ROWS", int),
            ("threshold", "SCREEN_THRESHOLD", int),
            ("task_name", "SCREEN_TASK_NAME", str),
        ):
            if environment.get(variable):
                values[key] = convert(environment[variable])
        return cls(**{**values, **overrides})
