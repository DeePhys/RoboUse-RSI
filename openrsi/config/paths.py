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
