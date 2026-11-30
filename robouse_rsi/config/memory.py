"""Memory data locations and retrieval/presentation defaults resolved by callers."""

from functools import lru_cache
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.utils.paths import external_assets


@lru_cache(maxsize=1)
def defaults():
    return load_mapping(Path(__file__).parent / "defaults/memory.json")


def bank_root(environment):
    """An initially empty, user-owned bank; no fallback to packaged lessons."""
    if environment.get("MEMORY_BANK"):
        return Path(environment["MEMORY_BANK"]).expanduser()
    return external_assets() / "data/memory/robocasa"


def fewshot_root(environment):
    return Path(environment.get("FEWSHOT_BANK") or external_assets() / "data/fewshot_bank")
