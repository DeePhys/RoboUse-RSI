"""Preflight the selected code policy dependencies without starting an episode."""

from openrsi.config.python_cells_source import ROBOT, verify_source


def check_dependencies():
    import importlib.util

    import httpx

    from openrsi.components.tools.python_cells.adapters import get_adapter
    from openrsi.runtime.code_execution.toolkit import ArmToolkit

    return {
        "source": verify_source(),
        "robot": get_adapter(ROBOT).name,
        "imports": [ArmToolkit.__name__, httpx.__name__],
        "sam3_installed": importlib.util.find_spec("sam3") is not None,
        "execution": "imports_only",
        "scored": False,
    }
