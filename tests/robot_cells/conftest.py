"""Geometry assets are optional downloads, never installed by test collection."""

import pytest

from robouse_rsi.config.robots.robodojo_x5 import ROBOT_MODEL_ROOT


@pytest.fixture(autouse=True)
def optional_geometry(request):
    needs_geometry = request.module.__name__.split(".")[-1] not in {
        "test_llm",
        "test_sandbox",
        "test_cell_errors",
    }
    if request.module.__name__.endswith("test_integration"):
        needs_geometry = request.node.name.startswith("test_cells_bind")
    if needs_geometry and not all(
        (ROBOT_MODEL_ROOT / name).is_file() for name in ("X5A.urdf", "robot_model.npz")
    ):
        pytest.skip("Download optional RoboDojo robot geometry to run geometric regression tests")
