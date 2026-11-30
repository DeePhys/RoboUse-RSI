"""Context presentation settings; environment compatibility is resolved outside renderers."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from robouse_rsi.config.documents import load_mapping


@lru_cache(maxsize=1)
def context_defaults():
    return load_mapping(Path(__file__).parent / "defaults/context.json")


@dataclass(frozen=True)
class ReviewPresentation:
    executor_description: str = context_defaults()["review"]["executor_description"]
    return_target: str = context_defaults()["review"]["return_target"]
    templates: dict | None = None


def review_templates(files=None):
    from robouse_rsi.config.prompt_sources import read_prompt

    templates = dict(context_defaults()["review"])
    if files is None:
        return templates
    if not isinstance(files, dict) or set(files) - {
        "common",
        "screen",
        "judge",
        "repair",
        "verification",
    }:
        raise ValueError(
            "Review prompt files support common, screen, judge, repair and verification"
        )
    for role, source in files.items():
        if source is not None:
            templates[role] = read_prompt(source)
    return templates


@dataclass(frozen=True)
class ReviewHistory:
    """Native review evidence selection, independent of model transport.

    Zero turns preserves the original current-window-only behavior. Positive
    values retain the first and recent judge turns in full, with abbreviated
    text for older turns, following Spotter's retention policy.
    """

    telemetry_chunks: int = 6
    keep_recent_turns: int = 0

    def __post_init__(self):
        for name in ("telemetry_chunks", "keep_recent_turns"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a nonnegative integer")


@dataclass(frozen=True)
class TelemetryPresentation:
    chunks: int
    pick_place_hold_hint: bool = False

    @classmethod
    def defaults(cls, schema):
        settings = context_defaults()["telemetry"]
        return cls(settings[schema + "_chunks"], settings["pick_place_hold_hint"])

    @classmethod
    def from_environment(cls, schema, environment):
        defaults = cls.defaults(schema)
        key = "RT_TEL_CHUNKS" if schema == "robotwin" else "TEL_CHUNKS"
        return cls(
            int(environment.get(key, defaults.chunks)),
            environment.get("TEL_PNP_HOLD", "1" if defaults.pick_place_hold_hint else "0") == "1",
        )
