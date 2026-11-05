"""Locations for experiment configuration, data and output."""

import os
from pathlib import Path

from openrsi.utils.paths import PROJECT_ROOT

CODE = PROJECT_ROOT
CONFIG = CODE / "openrsi/config/icl"


def data_root(value=None):
    return (
        Path(value or os.environ.get("OPENRSI_DATA_ROOT", CODE / "data/robodojo"))
        .expanduser()
        .resolve()
    )


def results_root(value=None):
    return (
        Path(value or os.environ.get("OPENRSI_RESULTS_ROOT", CODE / "runs")).expanduser().resolve()
    )


def datasets_root(value=None):
    """Shared, portable training collection; separate from runtime logs/assets."""
    return (
        Path(value or os.environ.get("OPENRSI_DATASET_ROOT", CODE / "data/datasets/default"))
        .expanduser()
        .resolve()
    )


def benchmark_root(name):
    defaults = {
        "robocasa": "RoboCasa",
        "robodojo": "RoboDojo",
        "robotwin": "RoboTwin",
        "libero_pro": "liberopro-reference",
        "libero": "libero-reference",
    }
    if name not in defaults:
        raise ValueError(f"Unknown benchmark: {name}; available: {', '.join(defaults)}")
    return (
        Path(os.environ.get(f"{name.upper()}_ROOT", CODE / "third_party" / defaults[name]))
        .expanduser()
        .resolve()
    )
