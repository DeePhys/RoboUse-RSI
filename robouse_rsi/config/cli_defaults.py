from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from robouse_rsi.config.documents import load_mapping


@lru_cache(maxsize=1)
def _defaults():
    return load_mapping(Path(__file__).with_name("defaults") / "cli.json")


def command_default(command, parameter):
    """Copy mutable defaults so one parser/run cannot change another's configuration."""
    return deepcopy(_defaults()[command][parameter])


def command_defaults(command: str) -> dict:
    """Return an independent copy of the defaults for one command."""
    return deepcopy(_defaults()[command])


def engine_model(engine):
    return command_default("engine_models", engine)
