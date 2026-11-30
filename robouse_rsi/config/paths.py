"""Locations for experiment configuration, data and output."""

import os
from pathlib import Path

from robouse_rsi.utils.paths import PROJECT_ROOT, external_assets

CODE = PROJECT_ROOT
CONFIG = CODE / "robouse_rsi/config/icl"


def data_root(value=None):
    return (
        Path(value or os.environ.get("ROBOUSE_RSI_DATA_ROOT", external_assets() / "data/robodojo"))
        .expanduser()
        .resolve()
    )


def results_root(value=None):
    return (
        Path(value or os.environ.get("ROBOUSE_RSI_RESULTS_ROOT", external_assets() / "runs"))
        .expanduser()
        .resolve()
    )


def datasets_root(value=None):
    """Shared, portable training collection; separate from runtime logs/assets."""
    return (
        Path(
            value
            or os.environ.get(
                "ROBOUSE_RSI_DATASET_ROOT", external_assets() / "data/datasets/default"
            )
        )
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
