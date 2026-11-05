"""Memory data locations and retrieval/presentation defaults resolved by callers."""

from functools import lru_cache
from pathlib import Path

from openrsi.config.documents import load_mapping
from openrsi.utils.paths import PROJECT_ROOT


@lru_cache(maxsize=1)
def defaults():
    return load_mapping(Path(__file__).parent / "defaults/memory.json")


def bank_root(environment):
    """An initially empty, user-owned bank; no fallback to packaged lessons."""
    if environment.get("MEMORY_BANK"):
        return Path(environment["MEMORY_BANK"]).expanduser()
    base = (
        PROJECT_ROOT / "data"
        if (PROJECT_ROOT / ".git").exists()
        else Path(environment.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "openrsi"
    )
    return base / "memory/robocasa"


def fewshot_root(environment):
    return Path(environment.get("FEWSHOT_BANK") or PROJECT_ROOT / "data/fewshot_bank")
