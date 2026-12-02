"""Process import setup for the RoboDojo simulator and policy workers."""

import sys

from robouse_rsi.integrations.benchmarks.dependencies import CUROBO, ISAACLAB, ROBODOJO
from robouse_rsi.utils.paths import PROJECT_ROOT

CODE = PROJECT_ROOT


def python_paths(role="policy"):
    if role not in ("policy", "sim"):
        raise ValueError("role must be policy or sim")
    if role == "policy":
        return [str(CODE)]
    return [
        str(CODE / "robouse_rsi/integrations/benchmarks/sim_imports"),
        str(CODE),
        str(ROBODOJO),
        str(ROBODOJO / "XPolicyLab"),
        str(CUROBO),
        *(str(p) for p in sorted((ISAACLAB / "source").glob("*")) if p.is_dir()),
    ]


def configure_imports(role="policy"):
    paths = python_paths(role)
    sys.path[:] = paths + [p for p in sys.path if p not in paths]
