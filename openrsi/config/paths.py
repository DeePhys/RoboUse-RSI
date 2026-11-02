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
        Path(value or os.environ.get("OPENRSI_RESULTS_ROOT", CODE / "runs/icl"))
        .expanduser()
        .resolve()
    )
