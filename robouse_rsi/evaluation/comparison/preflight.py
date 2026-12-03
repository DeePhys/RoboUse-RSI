"""Import-only checks in each selected interpreter before queue work starts.

No policy, simulator, network client or GPU tensor is constructed. Optional
dependencies stay out of the controller process, including RoboScope itself.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from robouse_rsi.evaluation.comparison.acceleration_cases import (
    METHODS,
    POLICY_METHODS,
    SAM3_METHODS,
    runtime_search_path,
)
from robouse_rsi.utils.paths import PROJECT_ROOT, external_assets

_COMMON = ("numpy", "scipy.spatial.transform", "PIL", "yaml", "requests", "jsonschema")
_SIMULATOR = (
    "cv2",
    "h5py",
    "omegaconf",
    "hydra",
    "transforms3d",
    "msgpack_numpy",
    "imageio_ffmpeg",
)
_POLICY_METHOD = {
    "roboicl": ("h5py", "cv2", "robouse_rsi.methods.robo_icl.policy"),
    "hexashell": (
        "httpx",
        "cv2",
        "transforms3d",
        "robouse_rsi.execution.code.cells.episode",
        "robouse_rsi.robotics.perception.multiview.scene",
    ),
    "pyrualean": ("httpx", "cv2", "transforms3d", "robouse_rsi.execution.code.native.episode"),
}
_SIM_METHOD = {
    "roboicl": ("robouse_rsi.execution.policies.icl.rollout",),
    "spotter": ("robouse_rsi.runtime.runners.window_supervision", "roboscope_kit.client"),
    "rpent": ("robouse_rsi.runtime.hosts.robodojo_agent", "roboscope_kit.client"),
    "roboprobe": ("robouse_rsi.runtime.hosts.motion.eef",),
    "hexashell": ("robouse_rsi.execution.code.cells.controller",),
    "pyrualean": ("robouse_rsi.execution.code.native.pyrualean",),
    "emerge": ("robouse_rsi.runtime.hosts.robodojo_agent", "roboscope_kit.client"),
    "embodied_evo": ("robouse_rsi.runtime.hosts.robodojo_agent",),
}

_PROBE = r"""
import importlib
import importlib.util
import json
import sys

request = json.load(sys.stdin)
errors = []
for name in request["imports"]:
    try:
        module = importlib.import_module(name)
        if not getattr(module, "__file__", None) and not getattr(module, "__path__", None):
            raise ImportError("Imported module has no filesystem origin")
    except Exception as exc:
        errors.append({"module": name, "error_type": type(exc).__name__, "error": str(exc),
                       "missing_module": getattr(exc, "name", None)})
for name in request["discover"]:
    try:
        if importlib.util.find_spec(name) is None:
            raise ModuleNotFoundError("No module named " + name, name=name)
    except Exception as exc:
        errors.append({"module": name, "error_type": type(exc).__name__, "error": str(exc),
                       "missing_module": getattr(exc, "name", None)})
if request.get("check_robot_geometry"):
    try:
        from robouse_rsi.config.robotics.geometry import check_robot_geometry
        check_robot_geometry()
    except Exception as exc:
        errors.append({"module": "robouse_rsi.config.robotics.geometry", "error_type": type(exc).__name__,
                       "error": str(exc)})
torch = sys.modules.get("torch")
if torch is not None and torch.cuda.is_initialized():
    errors.append({"module": "torch.cuda", "error_type": "UnexpectedInitialization",
                   "error": "Import-only preflight unexpectedly initialized CUDA"})
print("ROBOUSE_RSI_IMPORT_PREFLIGHT=" + json.dumps(errors))
"""


def _absolute(value):
    path = Path(value).expanduser()
    return (path if path.is_absolute() else PROJECT_ROOT / path).absolute()


def check_runtime_dependencies(machine, methods):
    """Return missing or broken dependency records; an empty list means pass.

    Import probes use the same interpreter symlink and benchmark root as the
    episode. IsaacLab is discovered without importing it or starting Isaac Sim.
    Missing benchmark source files fail before subprocesses are created.
    """
    methods = tuple(methods)
    if not methods or set(methods) - set(METHODS):
        raise ValueError("Dependency preflight requires known RSI methods")
    root = _absolute(
        machine.get("benchmark_root", machine.get("data_root", external_assets() / "data/robodojo"))
    )
    errors = []
    for relative, is_directory in (
        ("env/global_configs.py", False),
        ("third_party/IsaacLab/source", True),
    ):
        path = root / relative
        exists = path.is_dir() if is_directory else path.is_file()
        if not exists:
            errors.append(
                {
                    "role": "sim_python",
                    "methods": list(methods),
                    "path": str(path),
                    "error_type": "FileNotFoundError",
                    "error": "RoboDojo source tree is incomplete",
                }
            )
    if shutil.which("ffmpeg", path=runtime_search_path(machine)) is None:
        errors.append(
            {
                "role": "sim_python",
                "methods": list(methods),
                "executable": "ffmpeg",
                "error_type": "FileNotFoundError",
                "error": "ffmpeg is absent from the episode PATH",
            }
        )
    if errors:
        return errors
    probes = {"sim_python": set(_COMMON + _SIMULATOR)}
    for method in methods:
        probes["sim_python"].update(_SIM_METHOD[method])
    policy_methods = set(methods) & (POLICY_METHODS | SAM3_METHODS | {"roboicl"})
    if policy_methods:
        probes["policy_python"] = set(_COMMON)
        for method in policy_methods:
            probes["policy_python"].update(_POLICY_METHOD.get(method, ()))
        if set(methods) & POLICY_METHODS:
            probes["policy_python"].update(
                (
                    "roboscope_kit.client",
                    "omegaconf",
                    "safetensors",
                    "rlinf.models.embodiment.openpi",
                )
            )
        if set(methods) & SAM3_METHODS:
            probes["policy_python"].update(("sam3.model_builder", "pycocotools.mask", "decord"))
    for role, modules in probes.items():
        interpreter = _absolute(
            machine.get(
                role,
                PROJECT_ROOT
                / (
                    ".venvs/robodojo/bin/python"
                    if role == "sim_python"
                    else ".venvs/reference-policy/bin/python"
                ),
            )
        )
        context = {
            "role": role,
            "python": str(interpreter),
            "methods": list(methods) if role == "sim_python" else sorted(policy_methods),
        }
        if not interpreter.is_file():
            errors.append(
                {
                    **context,
                    "error_type": "FileNotFoundError",
                    "error": "Python interpreter is absent",
                }
            )
            continue
        python_paths = [PROJECT_ROOT]
        if role == "sim_python":
            python_paths.extend((root, root / "XPolicyLab", root / "third_party/curobo"))
            python_paths.extend(
                path
                for path in sorted((root / "third_party/IsaacLab/source").iterdir())
                if path.is_dir()
            )
        environment = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join(map(str, python_paths)),
            "PYTHONNOUSERSITE": "1",
            "PATH": runtime_search_path(machine),
            "ROBODOJO_ROOT": str(root),
            "CUDA_VISIBLE_DEVICES": "",
            "JAX_PLATFORMS": "cpu",
        }
        request = {
            "imports": sorted(modules),
            "discover": ["isaaclab", "isaacsim"] if role == "sim_python" else [],
            "check_robot_geometry": role == "policy_python" and "hexashell" in methods,
        }
        try:
            completed = subprocess.run(
                [str(interpreter), "-c", _PROBE],
                input=json.dumps(request),
                text=True,
                capture_output=True,
                cwd=PROJECT_ROOT,
                env=environment,
                timeout=45,
            )
            reports = [
                line.split("=", 1)[1]
                for line in completed.stdout.splitlines()
                if line.startswith("ROBOUSE_RSI_IMPORT_PREFLIGHT=")
            ]
            if completed.returncode or len(reports) != 1:
                errors.append(
                    {
                        **context,
                        "error_type": "PreflightProcessError",
                        "error": completed.stderr[-2000:] or "Dependency probe returned no report",
                    }
                )
            else:
                errors.extend({**context, **item} for item in json.loads(reports[0]))
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            errors.append({**context, "error_type": type(exc).__name__, "error": str(exc)})
    return errors
