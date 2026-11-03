"""Memory data locations and retrieval/presentation defaults resolved by callers."""

from functools import lru_cache
from pathlib import Path

from openrsi.config.documents import load_mapping
from openrsi.utils.paths import PACKAGE_ROOT, PROJECT_ROOT


@lru_cache(maxsize=1)
def defaults():
    return load_mapping(Path(__file__).parent / "defaults/memory.json")


def bank_root(environment):
    return Path(environment.get("MEMORY_BANK") or PACKAGE_ROOT / "components/memory/banks/robocasa")


def fewshot_root(environment):
    return Path(environment.get("FEWSHOT_BANK") or PROJECT_ROOT / "data/fewshot_bank")
