"""Locate optional files used by integration tests."""

import os

import pytest

from robouse_rsi.utils.paths import external_assets


def asset_file(relative):
    path = external_assets() / relative
    if not path.exists():
        if os.environ.get("ROBOUSE_RSI_ASSETS"):
            pytest.fail(f"Missing file in the configured external assets directory: {path}")
        pytest.skip(f"External file required: {relative} (set ROBOUSE_RSI_ASSETS)")
    return path
