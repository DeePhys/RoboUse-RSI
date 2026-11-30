"""Preflight the selected code policy dependencies without starting an episode."""

from robouse_rsi.config.python_cells_source import ROBOT, verify_source


def check_dependencies():
    import importlib.util

    import httpx

    from robouse_rsi.execution.code.dialogue.toolkit import ArmToolkit
    from robouse_rsi.execution.code.primitives.adapters import get_adapter

    return {
        "source": verify_source(),
        "robot": get_adapter(ROBOT).name,
        "imports": [ArmToolkit.__name__, httpx.__name__],
        "sam3_installed": importlib.util.find_spec("sam3") is not None,
        "execution": "imports_only",
        "scored": False,
    }
