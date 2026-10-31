"""Context presentation settings; environment compatibility is resolved outside renderers."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from openrsi.config.documents import load_mapping


@lru_cache(maxsize=1)
def context_defaults():
    return load_mapping(Path(__file__).parent / "defaults/context.json")


@dataclass(frozen=True)
class ReviewPresentation:
    executor_description: str = context_defaults()["review"]["executor_description"]
    return_target: str = context_defaults()["review"]["return_target"]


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
