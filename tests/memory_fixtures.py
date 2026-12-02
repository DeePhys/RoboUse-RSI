"""Load the external memory sample used by storage and retrieval tests."""

import json

from external_assets import asset_file


def sample_memory():
    return tuple(json.loads(asset_file("tests/fixtures/memory_sample.json").read_text()))
