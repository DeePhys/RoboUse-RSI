"""Provenance of the owned Python-cell baseline; no external method checkout."""

COMMIT = "a8ed9fab9084c971d684136faf6d21e1afabd5b0"
URL = "https://github.com/DAGroup-PKU/PyRUA-Lean"
ROBOT = "robodojo_xpl_rgb"


def verify_source():
    return {"url": URL, "commit": COMMIT, "implementation": "openrsi"}


def check_dependencies():
    import importlib.util

    import httpx

    from openrsi.components.tools.python_cells.adapters import get_adapter
    from openrsi.components.tools.python_cells.cells import ArmToolkit

    return {
        "source": verify_source(),
        "robot": get_adapter(ROBOT).name,
        "imports": [ArmToolkit.__name__, httpx.__name__],
        "sam3_installed": importlib.util.find_spec("sam3") is not None,
        "execution": "imports_only",
        "scored": False,
    }
