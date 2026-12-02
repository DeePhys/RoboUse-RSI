"""Keep automatic dataset exports isolated from the user's training collection."""

import pytest


@pytest.fixture(autouse=True)
def isolated_dataset_collection(tmp_path, monkeypatch):
    monkeypatch.setenv("ROBOUSE_RSI_DATASET_ROOT", str(tmp_path / "datasets"))
